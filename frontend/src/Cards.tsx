import { ArrowIcon, JobIcon } from './icons'
import type { Attachment, Job } from './api'

export function FileCard({ file }: { file: Attachment }) {
  const type = file.name.split('.').pop()?.toLowerCase() === 'pdf' ? 'PDF' : 'DOC'
  const size = file.size < 1024 * 1024 ? `${Math.max(1, Math.round(file.size / 1024))} KB` : `${(file.size / 1024 / 1024).toFixed(1)} MB`
  return (
    <div className="file">
      <b className={type}>{type}</b>
      <span><strong>{file.name}</strong><small>{size}</small></span>
    </div>
  )
}

export function JobCards({ jobs }: { jobs: Job[] }) {
  return (
    <ol className="jobs">
      {jobs.map((job) => (
        <li key={job.url}>
          <a href={job.url} target="_blank" rel="noreferrer"><JobIcon /><strong>{job.title}</strong><span>View job<ArrowIcon /></span></a>
          <p className="facts">{[job.company, job.location, job.mode && job.mode !== 'office' ? job.mode : '', job.experience].filter(Boolean).join(' · ')}</p>
          {job.match && <p><b className={`match ${job.match.split(' ')[0].toLowerCase()}`}>{job.match}</b>{job.reason}</p>}
          {!!job.missing?.length && <p className="missing">Not on your resume: {job.missing.join(', ')}</p>}
        </li>
      ))}
    </ol>
  )
}
