import React,{useCallback,useEffect,useMemo,useState}from'react';
import{ArrowLeft,ChevronRight,ClipboardCheck,FileSearch,RefreshCw,Search,Users,Video}from'lucide-react';
import GlowLoader from './GlowLoader';
import{apiFetch,isAnalysisStale,readJson,shownError}from'./apiClient';
import{LoadProblem}from'./ErrorPage';
import useRetryWhenBack from'./useRetryWhenBack';
import{assessmentOutcomes,attemptPercent,barFill,componentLabel,qualificationTone,scoreBands,sentenceCase,sharePercent}from'./analysisData';

function FinalAvatar({src,name,apiBase,token,onUnauthorized}){const[url,setUrl]=useState('');useEffect(()=>{let active=true;let objectUrl='';if(src)apiFetch({base:apiBase,path:src,token,onUnauthorized}).then(response=>response.ok?response.blob():Promise.reject()).then(blob=>{if(active){objectUrl=URL.createObjectURL(blob);setUrl(objectUrl)}}).catch(()=>setUrl(''));return()=>{active=false;if(objectUrl)URL.revokeObjectURL(objectUrl)}},[src,apiBase,token,onUnauthorized]);return <span className="avatar final-avatar">{url?<img src={url} alt={`${name} profile`}/>:name?.[0]?.toUpperCase()||'?'}</span>}

// Chart colours are theme tokens (theme-nocturne.css), checked for colour-blind separation and contrast in both themes.
const TONE={main:'var(--viz-main)',attention:'var(--viz-attention)',third:'var(--viz-third)',quiet:'var(--viz-quiet)'};
const RING=2*Math.PI*42;
const MODULES=[['ATS',FileSearch],['Assessments',ClipboardCheck],['AI Interview',Video]];
const plural=(count,word)=>`${count} ${word}${count===1?'':'s'}`;

function ModuleTabs({module,onChange}){return <div className="analysis-module-tabs" role="group" aria-label="Results to show">{MODULES.map(([name,Icon])=><button type="button" key={name} className={module===name?'selected':''} aria-pressed={module===name} onClick={()=>onChange(name)}><Icon size={15} aria-hidden="true"/>{name}</button>)}</div>}

function StatCard({icon:Icon,label,value,hint,percent=null}){return <section className="final-stat"><div className="final-stat-top"><span>{label}</span><Icon size={17} aria-hidden="true"/></div><b>{value}</b>{percent!=null&&<span className="final-meter" aria-hidden="true"><i style={{width:`${barFill(percent,100)}%`}}/></span>}<small>{hint}</small></section>}

function ChartCard({title,hint,children}){return <section className="panel final-chart-card"><header><h2>{title}</h2>{hint&&<p>{hint}</p>}</header>{children}</section>}

function EmptyChart({children}){return <p className="analysis-empty">{children}</p>}

function Donut({segments,label,value,empty='No records yet.'}){
 const shown=segments.filter(item=>Number(item.value)>0);
 const total=shown.reduce((sum,item)=>sum+Number(item.value),0);
 if(!total)return <EmptyChart>{empty}</EmptyChart>;
 const gap=shown.length>1?2:0;
 const starts=shown.map((_,index)=>shown.slice(0,index).reduce((sum,item)=>sum+Number(item.value),0)/total*RING);
 return <div className="analysis-donut-wrap"><div className="analysis-donut"><svg viewBox="0 0 100 100" aria-hidden="true"><circle className="analysis-donut-track" cx="50" cy="50" r="42"/>{shown.map((item,index)=>{const length=Math.max(1,Number(item.value)/total*RING-gap);return <circle key={item.label} cx="50" cy="50" r="42" stroke={item.color} strokeDasharray={`${length} ${RING-length}`} strokeDashoffset={-starts[index]} transform="rotate(-90 50 50)"><title>{`${item.label}: ${item.value} (${sharePercent(item.value,total)}%)`}</title></circle>})}</svg><div><b>{value??total}</b><small>{label}</small></div></div><ul className="analysis-legend">{segments.map(item=><li key={item.label}><i style={{background:item.color}}/><span>{item.label}</span><b>{item.value}</b><small>{sharePercent(item.value,total)}%</small></li>)}</ul></div>
}

function Columns({items=[],unit,empty='No scores yet.'}){
 const total=items.reduce((sum,item)=>sum+(Number(item.value)||0),0);
 if(!total)return <EmptyChart>{empty}</EmptyChart>;
 const max=Math.max(...items.map(item=>Number(item.value)||0));
 return <ol className="analysis-columns">{items.map(item=><li key={item.label} className={item.value?'':'is-empty'} data-tip={`${plural(item.value,unit)} of ${total} (${sharePercent(item.value,total)}%)`}><div><b>{item.value}</b><i style={{height:`${barFill(item.value,max)}%`}}/></div><small>{item.label}</small></li>)}</ol>
}

function Bars({items=[],max,suffix='',tone=TONE.main,empty='No records yet.'}){
 if(!items.length)return <EmptyChart>{empty}</EmptyChart>;
 const scale=max||Math.max(1,...items.map(item=>Number(item.value)||0));
 return <ul className={`analysis-bars${items.length>6?' is-long':''}`}>{items.map((item,index)=><li className="analysis-bar" key={`${item.label}-${index}`} data-tip={item.tip}><span>{item.label}</span><b>{item.value}{suffix}</b><div aria-hidden="true"><i style={{width:`${barFill(item.value,scale)}%`,background:tone}}/></div></li>)}</ul>
}

function ScoreSummary({report,title}){
 const stale=isAnalysisStale(report);const score=report.score??report.overall_score;
 return <div className="final-score-banner"><div className="analysis-donut"><svg viewBox="0 0 100 100" aria-hidden="true"><circle className="analysis-donut-track" cx="50" cy="50" r="42"/>{!stale&&score>0&&<circle cx="50" cy="50" r="42" stroke={report.qualification_status==='QUALIFIED'?TONE.main:TONE.attention} strokeDasharray={`${Math.min(100,score)/100*RING} ${RING}`} transform="rotate(-90 50 50)"/>}</svg><div><b>{stale?'—':score??'—'}</b><small>out of 100</small></div></div><div><span className={`badge ${stale?'amber':qualificationTone(report.qualification_status)}`}>{stale?'Reanalysis required':sentenceCase(report.qualification_status)||'Resume analysis'}</span><h3>{title}</h3><p>{stale&&score!=null?`Historical score: ${score}/100`:'Evidence-based resume match'}</p></div></div>
}

function ComponentBars({scores}){return <Bars max={100} items={Object.entries(scores||{}).filter(([,value])=>Number.isFinite(value)).map(([name,value])=>({label:componentLabel(name),value:Math.round(value)}))} empty="No component scores are saved for this analysis."/>}

function AttemptRow({row,showTime=false}){const percent=attemptPercent(row);const when=row.submitted_at?new Date(row.submitted_at):null;return <article className="final-result-row"><span><b>{row.title}</b><small>{sentenceCase(row.assessment_type)}{when&&` · ${showTime?when.toLocaleString():when.toLocaleDateString()}`}</small></span><strong>{percent==null?'—':`${percent}%`}</strong><span className={`badge ${row.passed?'green':row.passed===false?'red':row.status==='submitted'?'blue':'amber'}`}>{row.passed?'Passed':row.passed===false?'Did not pass':row.status==='pending_review'?'Awaiting review':sentenceCase(row.status)}</span></article>}

const interviewTone=status=>status==='completed'?'green':status==='cancelled'?'amber':'blue';
function InterviewSummary({row}){return <><span><b>{row.job_title}</b><small>{row.interview_type==='hr'?'HR':sentenceCase(row.interview_type)} · {new Date(row.scheduled_at).toLocaleString()}</small></span><span className={`badge ${interviewTone(row.status)}`}>{sentenceCase(row.status)}</span></>}

// What each request in load() brings, in the same order, for the message when one fails.
const ADMIN_SOURCES=['ATS results','student list','assessment results','interview summary','interviews'];
const STUDENT_SOURCES=['ATS results','assessment results','interviews'];

export default function FinalAnalysisModule({token,user,apiBase='',onUnauthorized}){
 const[busy,setBusy]=useState(true),[error,setError]=useState(''),[summary,setSummary]=useState(null),[attempts,setAttempts]=useState([]),[interviewStats,setInterviewStats]=useState(null),[interviews,setInterviews]=useState([]),[applications,setApplications]=useState([]),[mine,setMine]=useState({available:[],attempts:[]}),[module,setModule]=useState('ATS'),[query,setQuery]=useState(''),[candidate,setCandidate]=useState(null),[candidateDetail,setCandidateDetail]=useState(null),[pageOffset,setPageOffset]=useState(0),[selectedApplication,setSelectedApplication]=useState(null),[atsReport,setAtsReport]=useState(null),[selectedInterview,setSelectedInterview]=useState(null),[videoUrl,setVideoUrl]=useState('');
 const admin=user?.role==='admin';
 const request=useCallback(async(path)=>{return readJson(await apiFetch({base:apiBase,path,token,onUnauthorized}),{signedIn:true})},[apiBase,token,onUnauthorized]);
 const[failed,setFailed]=useState([]);
 const load=useCallback(async()=>{
  setBusy(true);setError('');
  const paths=admin?['/api/admin/analytics',`/api/admin/candidates?limit=100&offset=${pageOffset}`,'/api/assessments/admin/attempts','/api/interviews/analytics','/api/interviews']:['/api/applications/my','/api/assessments/mine','/api/interviews'];
  const results=await Promise.allSettled(paths.map(path=>request(path)));
  const valueAt=index=>results[index]?.status==='fulfilled'?results[index].value:null;
  const sources=admin?ADMIN_SOURCES:STUDENT_SOURCES;const rejected=results.flatMap((result,index)=>result.status==='rejected'?[{source:sources[index],reason:result.reason}]:[]);setFailed(rejected.map(item=>item.source));
  if(admin){
   const ats=valueAt(0)||{};const people=valueAt(1)||{items:[],total:0};
   setSummary({ats,people:{items:Array.isArray(people.items)?people.items:[],total:Number(people.total)||0}});
   const testAttempts=valueAt(2);setAttempts(Array.isArray(testAttempts)?testAttempts:Array.isArray(testAttempts?.items)?testAttempts.items:[]);
   setInterviewStats(valueAt(3)||{});const sessions=valueAt(4);setInterviews(Array.isArray(sessions)?sessions:Array.isArray(sessions?.items)?sessions.items:[]);
  }else{
   const apps=valueAt(0);setApplications(Array.isArray(apps)?apps:[]);
   const assessments=valueAt(1);setMine(assessments&&typeof assessments==='object'?assessments:{available:[],attempts:[]});
   const sessions=valueAt(2);setInterviews(Array.isArray(sessions)?sessions:Array.isArray(sessions?.items)?sessions.items:[]);
  }
  const explained=rejected.filter(item=>!item.reason?.unreachable);
  if(explained.length)setError(`These could not be loaded: ${explained.map(item=>item.source).join(', ')}. Everything else is shown.`);
  setBusy(false);
 },[admin,pageOffset,request]);
 useEffect(()=>{load()},[load]);
 useRetryWhenBack(failed.length>0,load);
 // An empty list is only called empty once its own request has succeeded.
 const whenEmpty=(source,message)=>busy?null:failed.includes(source)?<LoadProblem title={`We couldn't load the ${source}`} onRetry={load}/>:message;
 useEffect(()=>()=>{if(videoUrl)URL.revokeObjectURL(videoUrl)},[videoUrl]);
 const visiblePeople=useMemo(()=>{const rows=Array.isArray(summary?.people?.items)?summary.people.items:[];const term=query.trim().toLowerCase();return rows.filter(row=>row&&(!term||`${row.student_name||''} ${row.student_email||''} ${row.register_number||''} ${row.department||''}`.toLowerCase().includes(term)))},[summary,query]);
 const completedAttempts=attempts.filter(row=>row.status==='submitted'||row.status==='pending_review');
 const scoredAttempts=completedAttempts.filter(row=>Number.isFinite(row.percentage));
 const outcomes=assessmentOutcomes(attempts);
 const assessmentAverage=scoredAttempts.length?Math.round(scoredAttempts.reduce((sum,row)=>sum+row.percentage,0)/scoredAttempts.length):null;
 const assessmentBands=scoreBands(scoredAttempts.map(row=>row.percentage));
 const assessmentsByType=Object.entries(scoredAttempts.reduce((map,item)=>{const key=item.assessment_type||'Other';(map[key]??=[]).push(item.percentage);return map},{})).map(([label,values])=>({label:sentenceCase(label),value:Math.round(values.reduce((a,b)=>a+b,0)/values.length),tip:`Average of ${plural(values.length,'scored test')}`}));
 async function openCandidate(row){setCandidate(row);setCandidateDetail(null);setSelectedApplication(null);setAtsReport(null);setSelectedInterview(null);setVideoUrl('');setError('');try{const detail=await request(`/api/admin/candidates/${row.student_id}`);setCandidateDetail(detail);const app=detail.applications?.find(item=>item.analysis);if(app){setSelectedApplication(app.id);setAtsReport(app.analysis)}}catch(e){setError(e.message)}}
 async function chooseApplication(id){setSelectedApplication(Number(id));setError('');try{setAtsReport(await request(`/api/ats/${id}`))}catch(e){setAtsReport(null);setError(e.message)}}
 async function openInterview(row){setSelectedInterview(row);setVideoUrl('');setError('');try{setSelectedInterview(await request(`/api/interviews/${row.id}`))}catch(e){setError(e.message)}}
 async function loadVideo(){if(!selectedInterview)return;try{const response=await apiFetch({base:apiBase,path:`/api/interviews/${selectedInterview.id}/recording`,token,onUnauthorized});if(!response.ok)throw new Error('Could not load the interview video.');const blob=await response.blob();setVideoUrl(URL.createObjectURL(blob))}catch(e){setError(e.message)}}
 const candidateAttempts=attempts.filter(row=>row.student_id===candidate?.student_id);
 const candidateInterviews=interviews.filter(row=>row.candidate_id===candidate?.student_id);
 const ownTests=mine.attempts||[];
 const studentAverages=applications.filter(row=>row.score!=null);

 const sessions=interviewStats?.sessions||{};
 const selectedJob=candidateDetail?.applications?.find(row=>row.id===selectedApplication)?.job_title;
 const errorBox=shownError(error)&&<div className="error hx-error-row" role="alert"><span>{error}</span>{failed.length>0&&<button type="button" className="retry-button" disabled={busy} onClick={load}>Try again</button>}</div>;

 if(!admin)return <div className="final-analysis-page">
  <header className="page-title"><div><p className="eyebrow">FINAL ANALYSIS</p><h1>My results</h1><p className="muted">Review your saved ATS, assessment, and interview results in one place.</p></div><button className="secondary" onClick={load}><RefreshCw size={15}/> Refresh</button></header>
  {errorBox}
  <div className="final-summary-grid is-three">
   <StatCard icon={FileSearch} label="Screened applications" value={studentAverages.length} hint="ATS results saved"/>
   <StatCard icon={ClipboardCheck} label="Assessment attempts" value={ownTests.length} hint="Practice tests are kept separate"/>
   <StatCard icon={Video} label="AI interviews" value={interviews.length} hint="Scheduled and completed"/>
  </div>
  <ModuleTabs module={module} onChange={setModule}/>
  <section className="panel final-analysis-card">{module==='ATS'?<>
   <h2>Resume analysis</h2>
   {studentAverages.length?studentAverages.map(row=>{const stale=isAnalysisStale(row)||row.qualification_status==='STALE';return <button className="final-result-row" key={row.id} onClick={()=>chooseApplication(row.id)}><span><b>{row.job_title}</b><small>{row.assessment_at?new Date(row.assessment_at).toLocaleDateString():'Saved result'}</small></span><strong>{isAnalysisStale(row)?'—':row.score??'—'}{!isAnalysisStale(row)&&row.score!=null&&<small>/100</small>}</strong><span className={`badge ${stale?'amber':qualificationTone(row.qualification_status)}`}>{stale?'Reanalysis required':sentenceCase(row.qualification_status)}</span></button>}):whenEmpty('ATS results',<p className="muted">Your ATS results will appear here after resume analysis.</p>)}
   {isAnalysisStale(atsReport)&&<div className="notice warning stale-analysis-notice" role="alert">This stored ATS result is historical because the resume or job criteria changed. Run an updated analysis before using it for review.</div>}
   {atsReport&&<div className="final-ats-detail"><ScoreSummary report={atsReport} title={atsReport.job_title||applications.find(row=>row.id===selectedApplication)?.job_title||'Selected application'}/><ComponentBars scores={atsReport.scores}/></div>}
  </>:module==='Assessments'?<>
   <h2>Assessment results</h2>
   {ownTests.length?ownTests.filter(row=>!row.is_practice).map(row=><AttemptRow row={row} key={row.attempt_id}/>):whenEmpty('assessment results',<p className="muted">Completed assessment results will appear here.</p>)}
  </>:<>
   <h2>AI interview sessions</h2>
   {interviews.length?interviews.map(row=><article className="final-result-row" key={row.id}><InterviewSummary row={row}/></article>):whenEmpty('interviews',<p className="muted">Your scheduled and completed interviews will appear here.</p>)}
  </>}</section>
  {busy&&<p className="muted final-loading" role="status"><GlowLoader/>Loading your results…</p>}
 </div>;

 if(candidate)return <div className="final-analysis-page">
  <header className="page-title"><div>
   <button className="text-button" onClick={()=>{setCandidate(null);setCandidateDetail(null);setSelectedInterview(null);setVideoUrl('')}}><ArrowLeft size={16}/> Back to class analysis</button>
   <p className="eyebrow">CANDIDATE REVIEW</p>
   <div className="final-review-person"><FinalAvatar src={candidate.photo_url} name={candidate.student_name} apiBase={apiBase} token={token} onUnauthorized={onUnauthorized}/><div><h1>{candidate.student_name}</h1><p className="muted">{candidate.register_number||'No register number'} · {candidate.department||'Department not provided'} · Recruiter review across HireX modules</p></div></div>
  </div></header>
  {errorBox}
  <ModuleTabs module={module} onChange={name=>{setModule(name);setSelectedInterview(null);setVideoUrl('')}}/>
  <section className="panel final-analysis-card">{module==='ATS'?<>
   <div className="final-card-head"><div><h2>ATS & resume analysis</h2><p className="muted">Choose the application result to review.</p></div>{candidateDetail?.applications?.some(row=>row.analysis)&&<label className="final-select">Application<select value={selectedApplication||''} onChange={e=>chooseApplication(e.target.value)}>{candidateDetail.applications.filter(row=>row.analysis).map(row=><option value={row.id} key={row.id}>{row.job_title} · {row.score}/100</option>)}</select></label>}</div>
   {atsReport?<>
    {isAnalysisStale(atsReport)&&<div className="notice warning stale-analysis-notice" role="alert">This stored ATS result is historical because the resume or job criteria changed. It should not guide a current decision until reanalysis.</div>}
    <div className="final-ats-detail"><ScoreSummary report={atsReport} title={selectedJob||atsReport.job_title||'Selected application'}/><ComponentBars scores={atsReport.scores}/></div>
    {(atsReport.required_skills||[]).length>0&&<div className="final-evidence-list"><h3>Required skill evidence</h3><div>{atsReport.required_skills.map((skill,index)=><article key={`${skill.skill}-${index}`}><b>{skill.skill}</b><span className={`badge ${skill.matched?'green':'amber'}`}>{sentenceCase(skill.evidence_level||skill.match_type)||'Review'}</span><small>{(skill.detailed_evidence||[]).join(' · ')||skill.reason||'No localized evidence'}</small></article>)}</div></div>}
   </>:candidateDetail||error?<p className="muted">No ATS analysis is available for this candidate yet.</p>:<p className="muted final-loading" role="status"><GlowLoader/>Loading this candidate’s results…</p>}
  </>:module==='Assessments'?<>
   <h2>Assessment analysis</h2>
   {candidateAttempts.length?candidateAttempts.map(row=><AttemptRow row={row} showTime key={row.attempt_id}/>):<p className="muted">No assigned assessment attempts are recorded for this student.</p>}
  </>:<>
   <h2>AI interview analysis</h2>
   {candidateInterviews.length>0&&!selectedInterview&&candidateInterviews.map(row=><button className="final-result-row" key={row.id} onClick={()=>openInterview(row)}><InterviewSummary row={row}/></button>)}
   {selectedInterview&&<>
    <button className="text-button" onClick={()=>setSelectedInterview(null)}><ArrowLeft size={15}/> Back to interviews</button>
    <div className="final-result-row"><InterviewSummary row={selectedInterview}/></div>
    {selectedInterview.video_available&&<button className="secondary" onClick={loadVideo}><Video size={15}/> Review interview recording</button>}
    {videoUrl&&<video className="final-video" controls src={videoUrl}/>}
    {selectedInterview.turns?.length?<div className="final-interview-turns">{selectedInterview.turns.map(turn=><article key={turn.id}><div><small>Question {turn.sequence} · {turn.competency}</small>{turn.evaluation?.score!=null&&<strong>{turn.evaluation.score}<small>/100</small></strong>}</div><h3>{turn.question}</h3><p><b>Answer</b>{turn.answer||'No answer saved.'}</p>{turn.evaluation?.evidence?.length>0&&<p><b>Evidence</b>{turn.evaluation.evidence.join(' · ')}</p>}{turn.evaluation?.improvements?.length>0&&<p><b>Communication coaching</b>{turn.evaluation.improvements.join(' · ')}</p>}{turn.evaluation?.human_review&&<span className="badge amber">Human review recommended</span>}</article>)}</div>:<p className="muted">No answers are recorded for this interview yet.</p>}
   </>}
   {candidateInterviews.length===0&&<p className="muted">No AI interviews are recorded for this student.</p>}
  </>}</section>
 </div>;

 return <div className="final-analysis-page">
  <header className="page-title"><div><p className="eyebrow">CLASS & CANDIDATE RESULTS</p><h1>Candidate evaluation & analytics</h1><p className="muted">Review ATS, assessment, and AI interview outcomes by module or candidate.</p></div><button className="secondary" onClick={load}><RefreshCw size={15}/> Refresh</button></header>
  {errorBox}
  {summary&&<>
   <div className="final-summary-grid">
    <StatCard icon={Users} label="Students" value={summary.people.total} hint="Registered students"/>
    <StatCard icon={FileSearch} label="ATS average" value={summary.ats.average_score==null?'—':`${summary.ats.average_score}%`} percent={summary.ats.average_score} hint={`${plural(summary.ats.total_resumes_screened||0,'resume')} analyzed`}/>
    <StatCard icon={ClipboardCheck} label="Assessment average" value={assessmentAverage==null?'—':`${assessmentAverage}%`} percent={assessmentAverage} hint={plural(completedAttempts.length,'completed attempt')}/>
    <StatCard icon={Video} label="Interview answer average" value={interviewStats?.average_score==null?'—':`${interviewStats.average_score}%`} percent={interviewStats?.average_score} hint={plural(sessions.completed||0,'completed interview')}/>
   </div>
   <ModuleTabs module={module} onChange={setModule}/>
   <div className="final-chart-grid">{module==='ATS'?<>
    <ChartCard title="ATS qualification" hint="Resumes that meet the job’s minimum score"><Donut label="screened" value={summary.ats.total_resumes_screened} segments={[{label:'Qualified',value:summary.ats.qualified||0,color:TONE.main},{label:'Not qualified',value:summary.ats.not_qualified||0,color:TONE.attention}]} empty="No resumes have been analyzed yet."/></ChartCard>
    <ChartCard title="Score distribution" hint="Number of resumes in each ATS score range"><Columns unit="resume" items={(summary.ats.score_distribution||[]).map(x=>({label:x.range,value:x.count}))} empty="No resumes have been analyzed yet."/></ChartCard>
    <ChartCard title="Resume evidence components" hint="Average score for each part of the ATS result"><Bars max={100} suffix="%" items={(summary.ats.component_performance||[]).map(x=>({label:componentLabel(x.component),value:x.average_score,tip:`Average of ${plural(x.count,'resume')}`}))} empty="Component averages appear after a resume is analyzed."/></ChartCard>
    <ChartCard title="Average score by department" hint="Average ATS score of analyzed resumes"><Bars max={100} suffix="%" items={(summary.ats.department_analysis||[]).map(x=>({label:x.department,value:x.average_score,tip:`${plural(x.screened,'resume')} analyzed`}))} empty="No resumes have been analyzed yet."/></ChartCard>
   </>:module==='Assessments'?<>
    <ChartCard title="Assessment outcomes" hint="Results of finished tests"><Donut label="completed" value={completedAttempts.length} segments={[{label:'Passed',value:outcomes.passed,color:TONE.main},{label:'Did not pass',value:outcomes.failed,color:TONE.attention},{label:'Awaiting review',value:outcomes.awaiting,color:TONE.quiet},...(outcomes.noPassMark?[{label:'No passing mark set',value:outcomes.noPassMark,color:TONE.third}]:[])]} empty="No tests have been finished yet."/></ChartCard>
    <ChartCard title="Score distribution" hint="Number of finished tests in each score range"><Columns unit="test" items={assessmentBands} empty="No finished tests have a score yet."/></ChartCard>
    <ChartCard title="Average by assessment type" hint="Average percentage of finished tests"><Bars max={100} suffix="%" items={assessmentsByType} empty="No finished tests have a score yet."/></ChartCard>
    <ChartCard title="Assessment records" hint="Every assigned attempt, finished or not"><dl className="final-figures"><div><dt>Attempts</dt><dd>{attempts.length}</dd></div><div><dt>In progress</dt><dd>{attempts.filter(row=>row.status==='in_progress').length}</dd></div><div><dt>Awaiting review</dt><dd>{attempts.filter(row=>row.status==='pending_review').length}</dd></div></dl></ChartCard>
   </>:<>
    <ChartCard title="Interview progress" hint="Every AI interview session by status"><Donut label="sessions" value={interviewStats?.total_sessions||0} segments={[{label:'Completed',value:sessions.completed||0,color:TONE.main},{label:'In progress',value:sessions.in_progress||0,color:TONE.attention},{label:'Scheduled',value:sessions.scheduled||0,color:TONE.third},{label:'Cancelled',value:sessions.cancelled||0,color:TONE.quiet}]} empty="No AI interviews have been scheduled yet."/></ChartCard>
    <ChartCard title="Answer score distribution" hint="Number of answers in each score range"><Columns unit="answer" items={(interviewStats?.score_distribution||[]).map(x=>({label:x.range,value:x.count}))} empty="No interview answers have been scored yet."/></ChartCard>
    <ChartCard title="Average by interview type" hint="Average answer score"><Bars max={100} suffix="%" items={(interviewStats?.by_type||[]).filter(x=>x.average_score!=null).map(x=>({label:x.interview_type==='hr'?'HR':sentenceCase(x.interview_type),value:x.average_score,tip:`Average of ${plural(x.answers_scored,'answer')}`}))} empty="No interview answers have been scored yet."/></ChartCard>
    <ChartCard title="Most explored competencies" hint="Number of questions asked on each topic"><Bars tone={TONE.third} items={(interviewStats?.competencies||[]).map(x=>({label:x.name,value:x.question_count}))} empty="No interview questions have been asked yet."/></ChartCard>
   </>}</div>
   <section className="panel final-candidate-panel">
    <div className="final-card-head"><div><h2>Student analysis</h2><p className="muted">Select a student to open module-wise results and recruiter review.</p></div><label className="final-search"><Search size={15} aria-hidden="true"/><input aria-label="Search students" value={query} onChange={e=>setQuery(e.target.value)} placeholder="Name, register number, or department"/></label></div>
    {visiblePeople.length>0&&<div className="final-candidate-list"><div className="final-candidate-head" aria-hidden="true"><span>Student</span><span>Department</span><span>Job role</span><span>ATS score</span><span>Result</span></div>{visiblePeople.map(row=>{const stale=row.analysis_stale||row.qualification_status==='STALE';return <button key={row.student_id} className="final-candidate-row" onClick={()=>openCandidate(row)}><span className="final-person"><span className="avatar" aria-hidden="true">{row.student_name?.[0]}</span><span><b>{row.student_name}</b><small>{row.register_number||row.student_email}</small></span></span><span>{row.department||'—'}</span><span>{row.job_title}</span><span className="final-row-score">{row.score==null?<em>Not scored</em>:<><strong>{row.score}</strong><span className="final-meter" aria-hidden="true"><i style={{width:`${barFill(row.score,100)}%`}}/></span></>}</span><span><span className={`badge ${stale?'amber':qualificationTone(row.qualification_status)}`}>{stale?'Reanalysis required':sentenceCase(row.qualification_status)||'Pending'}</span></span><ChevronRight size={16} aria-hidden="true"/></button>})}</div>}
    {visiblePeople.length===0&&whenEmpty('student list',<p className="muted final-empty">{query.trim()?'No students match that search.':'No students have registered yet.'}</p>)}
    {(summary?.people?.total||0)>100&&<div className="pagination"><button className="secondary" disabled={!pageOffset} onClick={()=>setPageOffset(Math.max(0,pageOffset-100))}>Previous 100</button><span>{pageOffset+1}–{Math.min(pageOffset+100,summary.people.total)} of {summary.people.total}</span><button className="secondary" disabled={pageOffset+100>=summary.people.total} onClick={()=>setPageOffset(pageOffset+100)}>Next 100</button></div>}
   </section>
  </>}
  {busy&&<p className="muted final-loading" role="status"><GlowLoader/>Loading module analysis…</p>}
 </div>;
}
