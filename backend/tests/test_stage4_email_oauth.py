"""Synthetic authentication verification and Google OAuth regression tests."""
import os
import unittest
from datetime import datetime, timedelta
import time
from urllib.parse import urlparse, parse_qs
from unittest.mock import patch

os.environ['HIREX_SECRET'] = 'stage4-auth-test-secret'
from fastapi.testclient import TestClient
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from jose import jwt
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization
from app import main
from app.auth import token_for
from app.database import Base, get_db, User, EmailVerificationCode, OAuthLoginState
from app.migrations.runner import LATEST_VERSION, run_migrations


def b64u(value):
    import base64
    return base64.urlsafe_b64encode(value).decode().rstrip('=')


class AuthVerificationOAuthTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.private_key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
        public = cls.private_key.public_key().public_numbers()
        cls.jwk = {'kty':'RSA','use':'sig','kid':'stage4-test-key','alg':'RS256','n':b64u(public.n.to_bytes((public.n.bit_length()+7)//8,'big')),'e':b64u(public.e.to_bytes((public.e.bit_length()+7)//8,'big'))}
        cls.private_pem = cls.private_key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()).decode()

    def setUp(self):
        self.engine=create_engine('sqlite://',connect_args={'check_same_thread':False},poolclass=StaticPool)
        Base.metadata.create_all(self.engine)
        self.Session=sessionmaker(bind=self.engine,autoflush=False,autocommit=False,expire_on_commit=False)
        def override_get_db():
            db=self.Session()
            try: yield db
            finally: db.close()
        main.app.dependency_overrides[get_db]=override_get_db
        self.client=TestClient(main.app)
        self.mail=[]
        self.mail_patch=patch.object(main,'send_auth_email',side_effect=lambda email,code,*args:self.mail.append((email,code)))
        self.mail_patch.start()
        self.smtp_patch=patch.object(main,'smtp_configured',return_value=True)
        self.smtp_patch.start()
        self.google_env=patch.dict(os.environ,{'HIREX_GOOGLE_CLIENT_ID':'synthetic-client-id','HIREX_GOOGLE_CLIENT_SECRET':'synthetic-client-secret','HIREX_GOOGLE_REDIRECT_URI':'http://localhost:8000/api/auth/google/callback','HIREX_FRONTEND_URL':'http://localhost:5173'})
        self.google_env.start()

    def tearDown(self):
        self.google_env.stop(); self.smtp_patch.stop(); self.mail_patch.stop()
        main.app.dependency_overrides.pop(get_db,None)
        self.client.close(); self.engine.dispose()

    def register_payload(self,email='student@example.com'):
        return {'name':'Synthetic Student','email':email,'password':'SecurePassword1!','department':'CSE','register_number':'SYN-001'}

    def register_student(self,email='student@example.com'):
        response=self.client.post('/api/auth/register',json=self.register_payload(email))
        self.assertEqual(response.status_code,200,response.text)
        self.assertNotIn('access_token',response.json())
        self.assertNotIn(self.mail[-1][1],response.text)
        with self.Session() as db: user=db.query(User).filter_by(email=email).one(); self.assertEqual(user.role,'student'); self.assertFalse(user.email_verified)
        return self.mail[-1][1]

    def test_registration_requires_mailbox_verification_and_issues_no_session(self):
        code=self.register_student()
        denied=self.client.post('/api/auth/login',json={'email':'student@example.com','password':'SecurePassword1!'})
        self.assertEqual(denied.status_code,401)
        self.assertNotIn(code,denied.text)
        protected=self.client.get('/api/auth/me',headers={'Authorization':'Bearer '+self._unverified_token()})
        self.assertEqual(protected.status_code,403)

    def _unverified_token(self):
        with self.Session() as db: return token_for(db.query(User).filter_by(email='student@example.com').one())

    def test_verification_succeeds_once_and_login_then_works(self):
        code=self.register_student()
        verified=self.client.post('/api/auth/verify-email',json={'email':'student@example.com','otp':code})
        self.assertEqual(verified.status_code,200,verified.text)
        self.assertTrue(verified.json()['user']['email'])
        self.assertTrue(self.client.get('/api/auth/me',headers={'Authorization':'Bearer '+verified.json()['access_token']}).is_success)
        self.assertEqual(self.client.post('/api/auth/verify-email',json={'email':'student@example.com','otp':code}).status_code,400)
        login=self.client.post('/api/auth/login',json={'email':'student@example.com','password':'SecurePassword1!'})
        self.assertEqual(login.status_code,200,login.text)

    def test_expired_code_is_rejected(self):
        code=self.register_student()
        with self.Session() as db:
            record=db.query(EmailVerificationCode).one(); record.expires_at=datetime.utcnow()-timedelta(seconds=1); db.commit()
        response=self.client.post('/api/auth/verify-email',json={'email':'student@example.com','otp':code})
        self.assertEqual(response.status_code,400)
        with self.Session() as db: self.assertFalse(db.query(User).one().email_verified)

    def test_resend_cooldown_suppresses_duplicate_delivery(self):
        self.register_student(); first_code=self.mail[0][1]
        response=self.client.post('/api/auth/verify-email/resend',json={'email':'student@example.com'})
        self.assertEqual(response.status_code,200); self.assertEqual(len(self.mail),1)
        with self.Session() as db:
            db.query(EmailVerificationCode).one().created_at=datetime.utcnow()-timedelta(seconds=61); db.commit()
        response=self.client.post('/api/auth/verify-email/resend',json={'email':'student@example.com'})
        self.assertEqual(response.status_code,200); self.assertEqual(len(self.mail),2)
        self.assertNotEqual(first_code,self.mail[1][1])

    def test_missing_provider_configuration_fails_closed_without_creating_state(self):
        with patch.object(main,'smtp_configured',return_value=False):
            response=self.client.post('/api/auth/register',json=self.register_payload())
        self.assertEqual(response.status_code,503)
        with patch.dict(os.environ,{'HIREX_GOOGLE_CLIENT_ID':'','HIREX_GOOGLE_CLIENT_SECRET':'','HIREX_GOOGLE_REDIRECT_URI':''}):
            response=self.client.get('/api/auth/google/start')
        self.assertEqual(response.status_code,503)
        with self.Session() as db:
            self.assertEqual(db.query(User).count(),0)
            self.assertEqual(db.query(OAuthLoginState).count(),0)

    def test_legacy_sqlite_schema_adds_verification_fields_as_unverified(self):
        legacy_engine=create_engine('sqlite://')
        try:
            with legacy_engine.begin() as connection:
                connection.exec_driver_sql('CREATE TABLE users (id INTEGER PRIMARY KEY, name VARCHAR(120), email VARCHAR(255), password_hash VARCHAR(255), role VARCHAR(20), created_at DATETIME)')
                connection.exec_driver_sql("INSERT INTO users (id,name,email,password_hash,role) VALUES (1,'Synthetic Legacy','legacy@example.com','not-a-real-hash','admin')")
            self.assertEqual(run_migrations(legacy_engine),LATEST_VERSION)
            with legacy_engine.connect() as connection:
                row=connection.exec_driver_sql('SELECT email_verified,google_sub FROM users WHERE id=1').one()
                self.assertEqual(row,(0,None))
                indexes=connection.exec_driver_sql("PRAGMA index_list('users')").fetchall()
                self.assertTrue(any(index[1]=='ix_users_google_sub' and index[2] for index in indexes))
        finally: legacy_engine.dispose()

    def google_id_token(self,nonce,**changes):
        now=int(time.time())
        claims={'iss':'https://accounts.google.com','aud':'synthetic-client-id','exp':now+300,'iat':now,'sub':'google-subject-1','email':'google@example.com','email_verified':True,'nonce':nonce}
        claims.update(changes)
        return jwt.encode(claims,self.private_pem,algorithm='RS256',headers={'kid':'stage4-test-key'})

    def test_google_token_signature_claims_and_nonce_are_validated(self):
        token=self.google_id_token('nonce-ok')
        with patch.object(main,'_google_jwks',return_value=[self.jwk]):
            self.assertEqual(main._google_verify_identity(token,'nonce-ok','synthetic-client-id')['sub'],'google-subject-1')
            for changes,nonce,client in [({'aud':'another-client'},'nonce-ok','synthetic-client-id'),({'iss':'https://evil.example'},'nonce-ok','synthetic-client-id'),({'exp':int(time.time())-5},'nonce-ok','synthetic-client-id'),({'email_verified':False},'nonce-ok','synthetic-client-id'),({'email':'not-an-email'},'nonce-ok','synthetic-client-id'),({},'wrong-nonce','synthetic-client-id')]:
                with self.subTest(changes=changes,nonce=nonce):
                    with self.assertRaises(Exception): main._google_verify_identity(self.google_id_token('nonce-ok',**changes),nonce,client)
            wrong_key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
            bad=jwt.encode({'iss':'https://accounts.google.com','aud':'synthetic-client-id','exp':int(time.time())+60,'iat':int(time.time()),'sub':'x','email':'x@example.com','email_verified':True,'nonce':'nonce-ok'},wrong_key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()).decode(),algorithm='RS256',headers={'kid':'stage4-test-key'})
            with self.assertRaises(Exception): main._google_verify_identity(bad,'nonce-ok','synthetic-client-id')

    def test_google_oauth_links_existing_verified_account_without_changing_admin_role_and_handoff_is_single_use(self):
        with self.Session() as db:
            admin=User(name='Synthetic Admin',email='google@example.com',password_hash='unused',role='admin',admin_type='recruiter',email_verified=True)
            db.add(admin); db.commit(); admin_id=admin.id
        start=self.client.get('/api/auth/google/start',follow_redirects=False); self.assertEqual(start.status_code,302,start.text)
        query=parse_qs(urlparse(start.headers['location']).query); state=query['state'][0]; nonce=query['nonce'][0]
        self.assertIn('httponly',start.headers['set-cookie'].lower()); self.assertIn('samesite=lax',start.headers['set-cookie'].lower())
        self.assertEqual(query['code_challenge_method'][0],'S256'); self.assertIn('code_challenge',query)
        token=self.google_id_token(nonce)
        with self.Session() as db: expected_verifier=db.query(OAuthLoginState).filter_by(state_hash=main.oauth_digest(state)).one().pkce_verifier
        with patch.object(main,'_google_exchange_code',return_value={'id_token':token}) as exchange, patch.object(main,'_google_jwks',return_value=[self.jwk]):
            callback=self.client.get('/api/auth/google/callback',params={'code':'synthetic-authorization-code-long','state':state},follow_redirects=False)
            self.assertEqual(callback.status_code,303,callback.text)
            self.assertNotIn('access_token',callback.headers['location'])
            handoff=parse_qs(urlparse(callback.headers['location'].replace('#','?')).query)['google_code'][0]
            result=self.client.post('/api/auth/google/exchange',json={'code':handoff})
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json()['user']['role'],'admin')
            self.assertEqual(exchange.call_args.args[2],expected_verifier)
            self.assertEqual(self.client.post('/api/auth/google/exchange',json={'code':handoff}).status_code,400)
            self.assertEqual(self.client.get('/api/auth/google/callback',params={'code':'synthetic-authorization-code-long','state':state}).status_code,400)
        with self.Session() as db:
            admin=db.get(User,admin_id); self.assertEqual(admin.google_sub,'google-subject-1'); self.assertEqual(admin.role,'admin')

    def test_google_does_not_create_account_or_link_unverified_account(self):
        start=self.client.get('/api/auth/google/start',follow_redirects=False); query=parse_qs(urlparse(start.headers['location']).query)
        token=self.google_id_token(query['nonce'][0])
        with patch.object(main,'_google_exchange_code',return_value={'id_token':token}), patch.object(main,'_google_jwks',return_value=[self.jwk]):
            response=self.client.get('/api/auth/google/callback',params={'code':'synthetic-authorization-code-long','state':query['state'][0]},follow_redirects=False)
        self.assertEqual(response.status_code,403)
        with self.Session() as db: self.assertEqual(db.query(User).count(),0)

        with self.Session() as db:
            db.add(User(name='Unverified',email='google@example.com',password_hash='unused',role='student',email_verified=False)); db.commit()
        start=self.client.get('/api/auth/google/start',follow_redirects=False); query=parse_qs(urlparse(start.headers['location']).query)
        token=self.google_id_token(query['nonce'][0])
        with patch.object(main,'_google_exchange_code',return_value={'id_token':token}), patch.object(main,'_google_jwks',return_value=[self.jwk]):
            response=self.client.get('/api/auth/google/callback',params={'code':'synthetic-authorization-code-long','state':query['state'][0]},follow_redirects=False)
        self.assertEqual(response.status_code,403)
        with self.Session() as db:
            user=db.query(User).one(); self.assertIsNone(user.google_sub); self.assertEqual(user.role,'student')

    def test_google_state_tampering_is_rejected_before_exchange(self):
        start=self.client.get('/api/auth/google/start',follow_redirects=False); state=parse_qs(urlparse(start.headers['location']).query)['state'][0]
        with patch.object(main,'_google_exchange_code') as exchange:
            response=self.client.get('/api/auth/google/callback',params={'code':'synthetic-authorization-code-long','state':'x'*32})
            other_browser=TestClient(main.app)
            try: cross_browser=other_browser.get('/api/auth/google/callback',params={'code':'synthetic-authorization-code-long','state':state})
            finally: other_browser.close()
        self.assertEqual(response.status_code,400); self.assertEqual(cross_browser.status_code,400); exchange.assert_not_called()

    def test_https_google_callback_uses_secure_state_cookie(self):
        with patch.dict(os.environ,{'HIREX_GOOGLE_REDIRECT_URI':'https://hirex.example/api/auth/google/callback'}):
            response=self.client.get('/api/auth/google/start',follow_redirects=False)
        self.assertEqual(response.status_code,302)
        self.assertIn('secure',response.headers['set-cookie'].lower())


if __name__=='__main__': unittest.main()

