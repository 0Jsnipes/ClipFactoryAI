import { useCallback, useEffect, useState } from 'react';
import { getApiUrl } from '../config';

const sections = ['Overview', 'Content Sources', 'Clips', 'Automation', 'Publishing', 'Analytics', 'Settings'];
const button = 'px-3 py-2 rounded-lg border border-edge bg-surface hover:bg-white/10 text-sm disabled:opacity-40';
const input = 'w-full rounded-lg bg-background border border-edge px-3 py-2 text-sm';
const emptySource = { name: '', kind: 'url', url: '', creator: '', topic: '', permission: 'pending', permission_note: '', enabled: true };

async function api(path, method = 'GET', body) {
  const token = sessionStorage.getItem('clipfactory_admin_token');
  const response = await fetch(getApiUrl('/api/automation' + path), {
    method, headers: { 'Content-Type': 'application/json', ...(token ? { 'X-Automation-Token': token } : {}) },
    ...(body === undefined ? {} : { body: JSON.stringify(body) }),
  });
  const data = await response.json();
  if (!response.ok) throw new Error(typeof data.detail === 'string' ? data.detail : `Request failed (${response.status})`);
  return data;
}

function Field({ label, children }) {
  return <label className="flex flex-col gap-1.5 text-sm text-muted">{label}{children}</label>;
}

const LOGO_POSITIONS = [
  ['top-left', 'Top left'], ['top-center', 'Top center'], ['top-right', 'Top right'],
  ['middle-left', 'Middle left'], ['center', 'Center'], ['middle-right', 'Middle right'],
  ['bottom-left', 'Bottom left'], ['bottom-center', 'Bottom center'], ['bottom-right', 'Bottom right'],
];
// Mirrors remotion/src/compositions/LogoWatermark.tsx so the preview matches the render.
function logoPreviewStyle(position, size, opacity) {
  const [row, col] = position === 'center' ? ['middle', 'center'] : position.split('-');
  const style = { position: 'absolute', width: `${size * 100}%`, opacity };
  const shift = [];
  if (col === 'left') style.left = '8%'; else if (col === 'right') style.right = '8%'; else { style.left = '50%'; shift.push('translateX(-50%)'); }
  if (row === 'top') style.top = '10%'; else if (row === 'bottom') style.bottom = '34%'; else { style.top = '50%'; shift.push('translateY(-50%)'); }
  if (shift.length) style.transform = shift.join(' ');
  return style;
}
const LOGO_FIELDS = ['logo_path', 'logo_position', 'logo_size', 'logo_opacity', 'logo_url'];

function SourceLogo({ item, busy, act }) {
  const [image, setImage] = useState(null);
  const [position, setPosition] = useState(item.logo_position || 'center');
  const [size, setSize] = useState(item.logo_size || 0.25);
  const [opacity, setOpacity] = useState(item.logo_opacity || 0.8);
  const preview = image || (item.logo_url ? getApiUrl(item.logo_url) : null);
  const pick = e => {
    const file = e.target.files?.[0];
    if (!file) return;
    const reader = new FileReader();
    reader.onload = () => setImage(reader.result);
    reader.readAsDataURL(file);
  };
  return <div className="w-full flex flex-wrap gap-4 items-start border border-edge rounded-lg p-3">
    <div aria-label="Logo placement preview" className="relative w-24 aspect-[9/16] rounded bg-gradient-to-b from-zinc-700 to-zinc-900 overflow-hidden shrink-0">
      <div className="absolute left-[12%] right-[12%] top-[66%] h-[8%] rounded bg-white/25" title="Captions" />
      {preview && <img src={preview} alt="" style={logoPreviewStyle(position, size, opacity)} />}
    </div>
    <div className="flex-1 min-w-[220px] grid sm:grid-cols-2 gap-3">
      <Field label="Watermark logo (PNG, JPG or WebP — transparent PNG works best)">
        <input type="file" accept="image/png,image/jpeg,image/webp" className="text-sm" onChange={pick} />
      </Field>
      <Field label="Position"><select className={input} value={position} onChange={e => setPosition(e.target.value)}>
        {LOGO_POSITIONS.map(([value, label]) => <option key={value} value={value}>{label}</option>)}</select></Field>
      <Field label={`Size: ${Math.round(size * 100)}% of video width`}>
        <input type="range" min="0.05" max="0.6" step="0.01" value={size} onChange={e => setSize(Number(e.target.value))} /></Field>
      <Field label={`Opacity: ${Math.round(opacity * 100)}%`}>
        <input type="range" min="0.1" max="1" step="0.05" value={opacity} onChange={e => setOpacity(Number(e.target.value))} /></Field>
      <div className="sm:col-span-2 flex flex-wrap gap-2">
        <button className={button} disabled={busy || !preview} onClick={() => act(async () => {
          await api(`/sources/${item.id}/logo`, 'PUT', { ...(image ? { image } : {}), position, size, opacity });
          setImage(null);
        }, 'Logo saved. New clips from this source will show it; use Regenerate for existing clips.')}>Save logo</button>
        {item.logo_url && <button className={button} disabled={busy} onClick={() => act(() => api(`/sources/${item.id}/logo`, 'DELETE', {}), 'Logo removed.')}>Remove logo</button>}
      </div>
    </div>
  </div>;
}

function Badge({ children }) {
  return <span className="text-xs rounded border border-edge px-2 py-1 text-muted">{String(children).replaceAll('_', ' ')}</span>;
}

export default function AutomationPanel() {
  const [section, setSection] = useState('Overview');
  const [data, setData] = useState(null);
  const [error, setError] = useState('');
  const [loadError, setLoadError] = useState('');
  const [notice, setNotice] = useState('');
  const [busy, setBusy] = useState(false);
  const [source, setSource] = useState(emptySource);
  const [accounts, setAccounts] = useState([]);
  const [score, setScore] = useState(0);
  const [schedule, setSchedule] = useState({});
  const [research, setResearch] = useState('');
  const [draftSettings, setDraftSettings] = useState(null);
  const [textEdits, setTextEdits] = useState({});
  const [presetJson, setPresetJson] = useState('');
  const [asset, setAsset] = useState({name:'',kind:'broll',path:'',license_status:'pending',license_note:'',attribution:'',topics:[]});
  const load = useCallback(async () => {
    const next = await api('/state');
    setData(next);
    setLoadError('');
  }, []);
  useEffect(() => {
    let active = true;
    const refresh = () => load().catch(e => { if (active) setLoadError(e.message); });
    refresh();
    const interval = setInterval(refresh, 5000);
    return () => { active = false; clearInterval(interval); };
  }, [load]);
  const act = async (action, message) => {
    setBusy(true); setError(''); setNotice('');
    try { await action(); await load(); setNotice(message || 'Saved.'); }
    catch (e) { setError(e.message); }
    finally { setBusy(false); }
  };
  const configure = patch => act(() => api('/settings', 'PATCH', patch));
  if (!data) return <div className="p-8" role="status">{loadError || error || 'Loading production dashboard…'}</div>;
  const settings = data.settings;
  const formSettings = { ...settings, ...(draftSettings || {}) };
  const workerOnline = data.worker_online;
  const jobCount = data.jobs.filter(j => ['queued', 'running'].includes(j.state)).length;
  const metricItems = [
    ['Clips today', `${data.overview.generated_today} / ${data.overview.target}`],
    ['Queued / processing', jobCount], ['Scheduled', data.overview.scheduled], ['Published', data.overview.published],
    ['Failed jobs', data.overview.failed_jobs], ['AI estimate / reserved', `$${data.overview.estimated_or_reserved_usd.toFixed(3)}`],
  ];
  return <section className="max-w-7xl mx-auto p-4 md:p-8 text-fg space-y-6">
    <div className="flex flex-wrap justify-between items-start gap-4">
      <div><p className="text-xs tracking-widest uppercase text-primary mb-2">ClipFactory AI</p>
        <h1 className="text-2xl font-semibold">Production control</h1>
        <p className="text-sm text-muted mt-2">{settings.time} · {settings.timezone} · {workerOnline ? 'Worker online' : 'Worker offline'}</p></div>
      <div className="flex flex-wrap gap-2">
        <button className={button} disabled={busy} onClick={() => configure({ enabled: !settings.enabled })}>{settings.enabled ? 'Pause production' : 'Resume production'}</button>
        <button className={button} disabled={busy || !settings.enabled} onClick={() => act(() => api('/run', 'POST', {}), 'Production run queued.')}>Run now</button>
        <button className={`${button} text-red-400 border-red-500/30`} disabled={busy} onClick={() => act(() => api('/stop-publishing', 'POST', {}), 'Publishing stopped. Existing GHL schedules must be cancelled in GHL.')}>Emergency stop</button>
      </div>
    </div>
    <nav aria-label="Production sections" className="flex overflow-x-auto border-b border-edge gap-5">
      {sections.map(item => <button key={item} onClick={() => setSection(item)} aria-current={section === item ? 'page' : undefined}
        className={`py-3 text-sm whitespace-nowrap border-b-2 ${section === item ? 'border-primary text-fg' : 'border-transparent text-muted'}`}>{item}</button>)}
    </nav>
    {(error || loadError) && <p role="alert" className="p-3 border border-red-500/30 rounded-lg text-red-300">{error || loadError}</p>}
    {notice && <p role="status" className="text-sm text-primary">{notice}</p>}
    {section === 'Overview' && <>
      <div className="grid grid-cols-2 lg:grid-cols-3 gap-4">{metricItems.map(([label, value]) => <div className="border border-edge bg-surface rounded-lg p-4" key={label}><p className="text-sm text-muted">{label}</p><p className="text-2xl font-semibold mt-3">{value}</p></div>)}</div>
      <progress aria-label="Daily clip target" className="w-full accent-primary" max={data.overview.target} value={data.overview.generated_today} />
      <div className="flex flex-wrap gap-3 text-sm text-muted"><Badge>{settings.auto_publish ? 'Auto publish enabled' : 'Public publishing disabled'}</Badge><Badge>{data.overview.free_disk_gb} GB free</Badge><Badge>{settings.concurrency} processing slot(s)</Badge></div>
      {data.system_health && <p className="text-sm text-muted">{data.system_health.cpu_count} CPU threads · {data.system_health.ram_available_gb ?? 'Unknown'} GB RAM available · GPU: {data.system_health.gpu.available ? `${data.system_health.gpu.name} · ${data.system_health.gpu.utilization_percent ?? '—'}% · ${data.system_health.gpu.vram_used_mb ?? '—'}/${data.system_health.gpu.vram_total_mb} MB VRAM` : 'unavailable in container'}</p>}
      <h2 className="text-lg font-medium">Daily production reports</h2>
      {!data.runs.length && <p className="text-muted text-sm">Add an authorized source to begin. The daily target never overrides quality or permission checks.</p>}
      {data.runs.map(run => <div key={run.id} className="border-b border-edge py-3 flex flex-wrap gap-3 justify-between text-sm"><span>{run.day}{run.daily_key ? '' : ' · manual'}</span><Badge>{run.state}</Badge><span>{run.report.generated ?? '—'} clips · {run.report.shortfall ?? '—'} shortfall · {run.report.failed_jobs ?? 0} failed jobs · {run.report.discovery_errors?.length ?? 0} failed sources</span>{run.report.unused_videos === 0 && <p className="w-full text-muted">No unused videos were left in your enabled sources. Add or enable a source to make more clips.</p>}</div>)}
    </>}
    {section === 'Content Sources' && <>
      <h2 className="text-lg font-medium">Authorized content library</h2>
      <form className="grid sm:grid-cols-2 gap-4 border border-edge rounded-lg p-4" onSubmit={e => { e.preventDefault(); act(async () => { await api('/sources', 'PUT', source); setSource(emptySource); }, 'Source saved.'); }}>
        <Field label="Source name"><input className={input} required value={source.name} onChange={e => setSource({ ...source, name: e.target.value })} /></Field>
        <Field label="Source type"><select className={input} value={source.kind} onChange={e => setSource({ ...source, kind: e.target.value })}>{['url', 'youtube', 'rss', 'podcast', 'local'].map(kind => <option key={kind}>{kind}</option>)}</select></Field>
        <Field label="URL or approved local directory"><input className={input} required value={source.url} onChange={e => setSource({ ...source, url: e.target.value })} /></Field>
        <Field label="Creator / attribution"><input className={input} value={source.creator} onChange={e => setSource({ ...source, creator: e.target.value })} /></Field>
        <Field label="Topic"><input className={input} value={source.topic} onChange={e => setSource({ ...source, topic: e.target.value })} /></Field>
        <Field label="Permission status"><select className={input} value={source.permission} onChange={e => setSource({ ...source, permission: e.target.value })}>{['pending', 'owned', 'licensed', 'partner', 'authorized', 'rejected'].map(p => <option key={p}>{p}</option>)}</select></Field>
        <div className="sm:col-span-2"><Field label="Permission evidence / confirmation"><textarea className={input} required={source.permission !== 'pending' && source.permission !== 'rejected'} value={source.permission_note} onChange={e => setSource({ ...source, permission_note: e.target.value })} /></Field></div>
        <button className={button} disabled={busy} type="submit">{source.id ? 'Update source' : 'Add source'}</button>
      </form>
      {data.sources.filter(s => s.enabled).map(item => <div key={item.id} className="flex flex-wrap items-center gap-3 border-b border-edge pb-3"><span className="flex-1 min-w-0"><strong>{item.name}</strong><p className="text-xs text-muted truncate">{item.url}</p></span><Badge>{item.permission}</Badge><button className={button} onClick={() => { const { created_at: _created, ...rest } = item; const editable = Object.fromEntries(Object.entries(rest).filter(([k]) => !LOGO_FIELDS.includes(k))); setSource({ ...editable, enabled: !!editable.enabled }); }}>Edit</button><button className={button} disabled={busy} onClick={() => act(() => api('/sources/' + item.id, 'DELETE', {}), 'Source disabled; history retained.')}>Remove</button><SourceLogo item={item} busy={busy} act={act} /></div>)}
      <h2 className="text-lg font-medium">Optional AI research</h2><p className="text-sm text-muted">Suggestions stay pending until permission is verified.</p>
      <div className="flex gap-2"><input aria-label="Research topic" className={input} value={research} onChange={e => setResearch(e.target.value)} placeholder="Topic to research" /><button className={button} disabled={busy || !research} onClick={() => act(() => api('/research', 'POST', { topic: research }), 'Suggestions added for review.')}>Research</button></div>
      <h2 className="text-lg font-medium">Discovered videos & history</h2>{data.candidates.map(c => <div key={c.id} className="border-b border-edge py-3 text-sm"><div className="flex gap-3"><span className="flex-1">{c.title}</span><Badge>{c.state}</Badge><span>{Math.round(c.score)} predicted</span></div><p className="text-muted mt-1">{c.reason}</p></div>)}
    </>}
    {section === 'Clips' && <>
      <Field label={`Minimum predicted engagement score: ${score}`}><input className="w-64" type="range" min="0" max="100" value={score} onChange={e => setScore(Number(e.target.value))} /></Field>
      <p className="text-sm text-muted">Scores are estimates. Every clip must pass technical and context checks before publishing.</p>
      {!data.clips.length && <p className="text-muted">Finished clips will appear here.</p>}
      <div className="grid md:grid-cols-2 xl:grid-cols-3 gap-5">{data.clips.filter(c => c.score >= score).map(clip => <article key={clip.id} className="border border-edge rounded-lg p-4 space-y-3">
        {clip.video_url && <video controls preload="none" src={getApiUrl(clip.video_url)} className="w-full max-h-80 bg-black rounded-lg" />}
        <h2 className="font-medium">{clip.title}</h2><div className="flex gap-2"><Badge>{clip.state}</Badge><Badge>{clip.score} predicted</Badge></div><p className="text-sm text-muted">{clip.reason}</p>
        {!!clip.qa.reasons.length && <p className="text-sm text-red-300">{clip.qa.reasons.join(', ')}</p>}
        <p className="text-xs text-muted">{clip.qa.semantic_review?.reason}</p>
        {clip.qa.editing && <p className="text-xs text-muted">{clip.qa.editing.preset} preset · {clip.qa.editing.silence_removed_seconds.toFixed(2)}s silence removed · {clip.qa.editing.speaker_turns.length} visual speaker turns</p>}
        <div className="flex flex-wrap gap-2"><button className={button} disabled={busy || !clip.qa.passed} onClick={() => act(() => api(`/clips/${clip.id}/approve`, 'POST', { approved: !clip.approved }))}>{clip.approved ? 'Revoke approval' : 'Approve'}</button>
          {clip.video_url && <a className={button} href={getApiUrl(clip.video_url)} download>Download</a>}
          {clip.editor_index != null && <a className={button} href={`?editorJob=${encodeURIComponent(clip.editor_job)}&clip=${clip.editor_index}`}>Edit captions & framing</a>}
          <button className={button} onClick={() => setTextEdits({ ...textEdits, [clip.id]: { title: clip.title,
            youtube_description: (clip.qa.descriptions?.youtube || clip.description).split('\nSource:')[0],
            tiktok_description: (clip.qa.descriptions?.tiktok || clip.description).split('\nSource:')[0] } })}>Edit titles & descriptions</button>
          <button className={button} disabled={busy} onClick={() => act(() => api(`/clips/${clip.id}/regenerate`, 'POST', {}), 'Regeneration queued with current caption and branding settings. Reapproval is required.')}>Regenerate</button>
        </div>
        {textEdits[clip.id] && <form className="space-y-3" onSubmit={e => { e.preventDefault(); act(async () => { await api(`/clips/${clip.id}`, 'PATCH', textEdits[clip.id]); const next = { ...textEdits }; delete next[clip.id]; setTextEdits(next); }, 'Metadata saved; approval required.'); }}>
          {[['title', 'Video title'], ['youtube_description', 'YouTube description'], ['tiktok_description', 'TikTok description']].map(([key, label]) => <Field key={key} label={label}><textarea className={input} required={key === 'title'} value={textEdits[clip.id][key]} onChange={e => setTextEdits({ ...textEdits, [clip.id]: { ...textEdits[clip.id], [key]: e.target.value } })} /></Field>)}
          <button className={button} disabled={busy} type="submit">Save metadata</button>
        </form>}
        <Field label="Schedule date and time (your local timezone)"><input type="datetime-local" className={input} value={schedule[clip.id] || ''} onChange={e => setSchedule({ ...schedule, [clip.id]: e.target.value })} /></Field>
        <div className="flex flex-wrap gap-2">{['youtube', 'tiktok'].filter(p => settings[`enable_${p}`]).map(platform => <button key={platform} className={button} disabled={busy || !clip.approved || clip.state !== 'ready'} onClick={() => act(() => api(`/clips/${clip.id}/publish`, 'POST', { platform, scheduled_at: schedule[clip.id] ? new Date(schedule[clip.id]).toISOString() : null }), 'Publishing request queued.')}>{schedule[clip.id] ? 'Schedule' : 'Draft'} · {platform}</button>)}</div>
      </article>)}</div>
    </>}
    {section === 'Automation' && <>
      <h2 className="text-lg font-medium">Persistent job queue</h2><p className="text-sm text-muted">Pause stops new production jobs. Work already processing finishes safely.</p>
      {data.jobs.map(job => <div key={job.id} className="flex flex-wrap gap-3 items-center border-b border-edge py-3 text-sm"><span className="flex-1">{job.kind} · {job.id.slice(0, 8)}</span><Badge>{job.state}</Badge><span className="text-muted">Attempt {job.attempts}</span>{job.data.diagnostic && <span>{job.data.diagnostic.stage}: {job.data.diagnostic.code}</span>}{job.error && <span className="text-red-300">{job.error}</span>}{job.state === 'failed' && <button className={button} disabled={busy} onClick={() => act(() => api(`/jobs/${job.id}/retry`, 'POST', {}))}>Retry</button>}</div>)}
    </>}
    {section === 'Publishing' && <>
      <div className="flex flex-wrap gap-3"><button className={button} disabled={busy} onClick={() => act(async () => setAccounts((await api('/ghl/accounts')).accounts), 'GHL connection verified.')}>Test GHL connection</button><Badge>{data.configured.GHL_ACCESS_TOKEN ? 'Token configured on server' : 'Token missing'}</Badge><Badge>{settings.e2e_verified ? 'Published path verified' : 'Published test required'}</Badge></div>
      {['youtube', 'tiktok'].map(platform => <div key={platform} className="flex flex-wrap gap-3 items-center"><label className="text-sm flex gap-2"><input type="checkbox" checked={settings[`enable_${platform}`]} onChange={e => configure({ [`enable_${platform}`]: e.target.checked })} />{platform}</label><select aria-label={`${platform} account`} className={input + ' max-w-md'} value={settings.accounts[platform] || ''} onChange={e => configure({ accounts: { ...settings.accounts, [platform]: e.target.value } })}><option value="">Select an account</option>{accounts.filter(a => a.platform === platform && a.active).map(a => <option value={a.id} key={a.id}>{a.name || a.id}</option>)}</select></div>)}
      <p className="text-sm text-muted">Publishing uses GHL-hosted media; R2 holds private backups. Instagram is disabled. Emergency stop blocks new submissions; cancel existing schedules directly in GHL.</p>
      <div className="grid sm:grid-cols-2 gap-4">{Object.entries(settings.accounts).filter(([, id]) => id).map(([platform, id]) => <Field label={`${platform} daily account limit`} key={id}><input className={input} type="number" min="1" max="100" defaultValue={settings.account_limits[id] || settings.post_limit} onBlur={e => { const value = Number(e.target.value); if (value !== (settings.account_limits[id] || settings.post_limit)) configure({ account_limits: { ...settings.account_limits, [id]: value } }); }} /></Field>)}</div>
      <button className={button} disabled={busy} onClick={() => act(() => api('/verify-launch', 'POST', {}), 'Published GHL-hosted test clips verified for all enabled platforms.')}>Verify published test clips</button>
      <label className="flex gap-2 text-sm"><input type="checkbox" checked={settings.auto_publish} disabled={busy || !settings.e2e_verified || settings.publishing_stopped} onChange={e => configure({ auto_publish: e.target.checked })} />Automatically approve and schedule quality-passed clips within daily limits</label>
      {settings.publishing_stopped && <button className={button} onClick={() => configure({ publishing_stopped: false })}>Allow draft submissions again</button>}
      <h2 className="text-lg font-medium">Publishing calendar & queue</h2>
      {!data.publishing.length && <p className="text-muted text-sm">No drafts or schedules yet. Approve a finished clip in Clips to create one.</p>}
      {data.publishing.map(post => <div key={post.id} className="border-b border-edge py-3 flex flex-wrap gap-3 text-sm items-center"><span className="flex-1">{post.platform} · {post.schedule_at ? new Date(post.schedule_at).toLocaleString() : 'Draft'}</span><Badge>{post.state}</Badge>{post.error && <span className="text-red-300">{post.error}</span>}{post.remote_id && <button className={button} disabled={busy} onClick={() => act(() => api(`/publishing/${post.id}/sync`, 'POST', {}))}>Sync status</button>}{post.state === 'failed' && <button className={button} disabled={busy || settings.publishing_stopped || !settings.e2e_verified} onClick={()=>act(()=>api(`/publishing/${post.id}/retry`,'POST',{scheduled_at:new Date(Date.now()+120000).toISOString()}),'Existing post retried for two minutes from now.')}>Retry existing post in 2 min</button>}{post.state === 'unknown' && <span className="text-amber-300">Check GHL before taking further action. No automatic retry.</span>}</div>)}
    </>}
    {section === 'Analytics' && <>
      <h2 className="text-lg font-medium">Performance & operating costs</h2>
      <button className={button} disabled={busy} onClick={() => act(() => api('/analytics/sync', 'POST', {}), 'Supported GHL account analytics synchronized.')}>Sync GHL analytics</button>
      {(data.account_analytics || []).map(account => <div className="border border-edge rounded-lg p-4 text-sm" key={account.id}>
        <h3 className="font-medium">{account.platform} · Last 7 days</h3>
        <div className="flex flex-wrap gap-4 mt-2">{['posts', 'impressions', 'likes', 'comments', 'followers'].map(metric => <span key={metric}>{metric}: {account.data.totals?.[metric] ?? 'Unavailable'}</span>)}</div>
      </div>)}
      <p className="text-sm text-muted">Engagement metrics remain unavailable until supported analytics are synchronized. Unavailable values are never counted as zero.</p>
      <div className="grid grid-cols-2 md:grid-cols-5 gap-3">{['Views', 'Likes', 'Comments', 'Shares', 'Retention'].map(metric => <div className="border border-edge p-4 rounded-lg" key={metric}><p className="text-muted text-sm">{metric}</p><p className="mt-2">Unavailable</p></div>)}</div>
      <p className="text-sm text-muted">Selection weights adjust only after at least ten measured publications per source.</p>
      {data.costs.map(cost => <div key={cost.id} className="flex justify-between border-b border-edge py-3 text-sm"><span>{cost.day} · {cost.job_id.slice(0, 8)}</span><span>{cost.actual_usd == null ? `Reserved $${cost.reserved_usd.toFixed(3)}; actual unavailable` : `Estimated $${cost.actual_usd.toFixed(5)}`}</span></div>)}
    </>}
    {section === 'Settings' && <>
      <h2 className="text-lg font-medium">Production configuration</h2>
      <form className="grid md:grid-cols-2 gap-4" onSubmit={e => { e.preventDefault(); act(async () => { await api('/settings', 'PATCH', draftSettings || {}); setDraftSettings(null); }); }}>
        {[
          ['time', 'Daily start time', 'time'], ['timezone', 'Timezone', 'text'], ['daily_target', 'Daily clip target', 'number'],
          ['post_limit', 'Daily posts per account', 'number'], ['concurrency', 'Concurrent processing jobs (1–4)', 'number'],
          ['daily_budget_usd', 'Daily AI spending limit (USD)', 'number'], ['ai_reservation_usd', 'Maximum reserved per AI operation (USD)', 'number'],
          ['min_score', 'Minimum predicted score', 'number'], ['min_free_gb', 'Minimum free disk (GB)', 'number'],
          ['retention_days', 'Temporary artifact retention (days)', 'number'], ['branding', 'Brand name', 'text'],
        ].map(([key, label, type]) => <Field key={key} label={label}><input className={input} type={type} step={type === 'number' ? 'any' : undefined} value={formSettings[key]} onChange={e => setDraftSettings({ ...(draftSettings || {}), [key]: type === 'number' ? Number(e.target.value) : e.target.value })} /></Field>)}
        <Field label="Preferred niches (comma separated)"><input className={input} value={(formSettings.niches || settings.niches).join(', ')} onChange={e => setDraftSettings({ ...(draftSettings || {}), niches: e.target.value.split(',').map(s => s.trim()) })} /></Field>
        <Field label="Editing preset"><select className={input} value={formSettings.editing_preset || 'auto'} onChange={e => setDraftSettings({...(draftSettings || {}),editing_preset:e.target.value})}>{['auto', ...(data.editing_preset_names || ['business','comedy','motivational','technology','interviews'])].map(name=><option key={name}>{name}</option>)}</select></Field>
        <div className="flex flex-wrap gap-4">{[['remove_silence','Remove long pauses'],['active_speaker','Follow visual speaker activity'],['broll_enabled','Use relevant licensed B-roll'],['music_enabled','Use licensed music with speech ducking']].map(([key,label])=><label className="flex gap-2 text-sm" key={key}><input type="checkbox" checked={!!formSettings[key]} onChange={e=>setDraftSettings({...(draftSettings || {}),[key]:e.target.checked})}/>{label}</label>)}</div>
        <Field label="Original commentary (optional, reviewed against each source)"><textarea className={input} maxLength={240} value={formSettings.commentary_text || ''} onChange={e=>setDraftSettings({...(draftSettings || {}),commentary_text:e.target.value})}/></Field>
        <button type="submit" className={button} disabled={busy}>Save configuration</button>
      </form>
      <details className="border border-edge rounded-lg p-4"><summary className="cursor-pointer text-sm">Customize editing profiles</summary>
        <p className="text-sm text-muted my-3">Override pause_ms, zoom, zoom_interval, font_size, max_words, template, highlight or speaker_hold per preset. Example: {`{"business":{"zoom":1.06,"pause_ms":700}}`}</p>
        <textarea aria-label="Editing profile overrides" className={input+' font-mono min-h-32'} value={presetJson || JSON.stringify(settings.editing_presets || {},null,2)} onChange={e=>setPresetJson(e.target.value)}/>
        <button className={button+' mt-3'} disabled={busy} onClick={()=>act(()=>api('/settings','PATCH',{editing_presets:JSON.parse(presetJson || '{}')}),'Editing profiles saved.')}>Save editing profiles</button>
      </details>
      <h2 className="text-lg font-medium">Licensed media library</h2>
      <p className="text-sm text-muted">Register files under uploads. B-roll is selected by topic match; music is optional. Pending licenses are never used automatically.</p>
      <form className="grid md:grid-cols-2 gap-4" onSubmit={e=>{e.preventDefault();act(async()=>{await api('/assets','PUT',asset);setAsset({name:'',kind:'broll',path:'',license_status:'pending',license_note:'',attribution:'',topics:[]});},'Licensed media registered.');}}>
        <Field label="Asset name"><input className={input} required value={asset.name} onChange={e=>setAsset({...asset,name:e.target.value})}/></Field>
        <Field label="Asset type"><select className={input} value={asset.kind} onChange={e=>setAsset({...asset,kind:e.target.value})}><option value="broll">B-roll</option><option value="music">Background music</option></select></Field>
        <Field label="Local media path"><input className={input} required placeholder="uploads/assets/video.mp4" value={asset.path} onChange={e=>setAsset({...asset,path:e.target.value})}/></Field>
        <Field label="Asset license status"><select className={input} value={asset.license_status} onChange={e=>setAsset({...asset,license_status:e.target.value})}>{['pending','owned','licensed','authorized','rejected'].map(p=><option key={p}>{p}</option>)}</select></Field>
        <Field label="License evidence"><textarea className={input} value={asset.license_note} onChange={e=>setAsset({...asset,license_note:e.target.value})}/></Field>
        <Field label="Media attribution"><input className={input} value={asset.attribution} onChange={e=>setAsset({...asset,attribution:e.target.value})}/></Field>
        <Field label="Relevant topics (comma separated)"><input className={input} value={asset.topics.join(', ')} onChange={e=>setAsset({...asset,topics:e.target.value.split(',').map(s=>s.trim()).filter(Boolean)})}/></Field>
        <button className={button} disabled={busy} type="submit">Register media</button>
      </form>
      {(data.licensed_assets || []).map(item=><div key={item.id} className="flex gap-3 text-sm border-b border-edge py-3"><span className="flex-1">{item.name} · {item.kind}</span><Badge>{item.license_status}</Badge></div>)}
      <p className="text-sm text-muted">Provider and storage credentials are read from server environment files. Restart services after changing credentials.</p>
      <div className="flex flex-wrap gap-2">{Object.entries(data.configured).map(([key, present]) => <Badge key={key}>{key}: {present ? 'configured' : 'missing'}</Badge>)}</div>
      <button className={button} disabled={busy} onClick={() => act(() => api('/backup', 'POST', {}), 'Database backup created.')}>Back up automation database</button>
    </>}
  </section>;
}
