import { useEffect, useMemo, useState } from 'react'
import { CheckCircle2, CircleAlert, ExternalLink, KeyRound, LoaderCircle, Save } from 'lucide-react'
import {
  fetchSetupStatus,
  saveSetupValues,
  type SetupField,
  type SetupStatus,
} from '../../lib/lifeApi'

const OPEN_SETUP_EVENT = 'shenzhou-open-setup'

export function openSetupPanel() {
  window.dispatchEvent(new CustomEvent(OPEN_SETUP_EVENT))
}

export function SetupPanel() {
  const [status, setStatus] = useState<SetupStatus | null>(null)
  const [draft, setDraft] = useState<Record<string, string>>({})
  const [open, setOpen] = useState(false)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    let active = true
    void fetchSetupStatus().then((next) => {
      if (!active) return
      setStatus(next)
      setDraft(Object.fromEntries(next.fields.map((field) => [field.key, field.secret ? '' : field.value])))
    }).catch((reason: unknown) => {
      if (!active) return
      const message = reason instanceof Error ? reason.message : '无法读取 API 配置'
      setError(
        /not found|404/i.test(message)
          ? '配置接口连不上。请确认本仓库后端在 8766 端口运行，并关掉其他占用 5190/8766 的沈昼进程后刷新。'
          : message,
      )
    })
    const onOpen = () => setOpen(true)
    window.addEventListener(OPEN_SETUP_EVENT, onOpen)
    return () => {
      active = false
      window.removeEventListener(OPEN_SETUP_EVENT, onOpen)
    }
  }, [])

  const grouped = useMemo(() => {
    if (!status) return []
    return status.groups.map((group) => ({
      ...group,
      fields: status.fields.filter((field) => field.group === group.id),
    }))
  }, [status])

  const save = async () => {
    if (!status) return
    setBusy(true)
    setError('')
    setMessage('')
    const values: Record<string, string> = {}
    for (const field of status.fields) {
      const next = draft[field.key]
      if (field.secret && !next?.trim()) continue
      values[field.key] = next ?? ''
    }
    try {
      const saved = await saveSetupValues(values)
      setStatus(saved)
      setDraft(Object.fromEntries(saved.fields.map((field) => [field.key, field.secret ? '' : field.value])))
      setMessage('配置已写入本机 .env。密钥不会回显到页面。改端口后请重启后端。')
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : '配置保存失败')
    } finally {
      setBusy(false)
    }
  }

  return (
    <section id="setup" className="overflow-hidden rounded-shenzhou-md border border-shenzhou-accent/25 bg-[linear-gradient(145deg,rgba(245,215,161,0.10),rgba(17,20,25,0.82)_60%)]">
      <header className="flex flex-wrap items-start justify-between gap-3 border-b border-shenzhou-border/70 px-4 py-4 md:px-5">
        <div>
          <div className="flex items-center gap-2 text-shenzhou-accent">
            <KeyRound className="h-4 w-4" aria-hidden />
            <h2 className="text-sm font-medium">API 配置</h2>
          </div>
          <p className="mt-1 max-w-2xl text-xs leading-5 text-shenzhou-text-muted">
            字段与 <code className="text-shenzhou-accent">.env.example</code> 一致，密钥只写入本机 <code className="text-shenzhou-accent">.env</code>。不登录、不注册；先用晨报，需要语音时再展开填写。
          </p>
        </div>
        <div className="flex flex-wrap items-center gap-2">
          {status && (
            <span className={`rounded-full border px-2.5 py-1 text-[10px] ${status.ready.doubao && status.ready.openai ? 'border-shenzhou-green/40 text-shenzhou-green' : 'border-shenzhou-accent/40 text-shenzhou-accent'}`}>
              {status.ready.doubao && status.ready.openai ? '核心 API 已就绪' : '播报前再填密钥即可'}
            </span>
          )}
          <button
            type="button"
            onClick={() => setOpen((value) => !value)}
            className="min-h-9 rounded-full border border-shenzhou-border px-3 text-xs text-shenzhou-text-muted hover:border-shenzhou-border-strong hover:text-shenzhou-text"
          >
            {open ? '收起配置' : '展开配置'}
          </button>
        </div>
      </header>

      {open && (
        <div className="grid gap-5 px-4 py-4 md:px-5">
          {grouped.map((group) => (
            <section key={group.id} className="grid gap-3 rounded-shenzhou-sm border border-shenzhou-border bg-shenzhou-card/45 p-4">
              <div>
                <h3 className="text-sm font-medium text-shenzhou-text">{group.title}</h3>
                <p className="mt-1 text-[11px] leading-5 text-shenzhou-text-muted">{group.summary}</p>
              </div>
              {group.id === 'x' && status && <XGuide guide={status.x_guide} ready={status.ready.x} />}
              <div className="grid gap-3 md:grid-cols-2">
                {group.fields.map((field) => (
                  <SetupFieldInput
                    key={field.key}
                    field={field}
                    value={draft[field.key] ?? ''}
                    onChange={(value) => setDraft((current) => ({ ...current, [field.key]: value }))}
                  />
                ))}
              </div>
            </section>
          ))}

          {(message || error) && (
            <p className={`text-xs ${error ? 'text-shenzhou-red' : 'text-shenzhou-accent'}`} role="status">
              {error || message}
            </p>
          )}

          <div className="flex flex-wrap items-center justify-between gap-3">
            <p className="text-[11px] leading-5 text-shenzhou-text-soft">
              豆包负责中文稿，OpenAI 负责播报。X 可以以后再配。
            </p>
            <button
              type="button"
              onClick={() => void save()}
              disabled={busy || !status}
              className="min-h-9 rounded-full bg-shenzhou-accent px-4 text-xs font-medium text-shenzhou-bg disabled:opacity-45"
            >
              {busy ? <LoaderCircle className="mr-1.5 inline h-3.5 w-3.5 animate-spin" aria-hidden /> : <Save className="mr-1.5 inline h-3.5 w-3.5" aria-hidden />}
              保存到本机 .env
            </button>
          </div>
        </div>
      )}
    </section>
  )
}

function XGuide({
  guide,
  ready,
}: {
  guide: SetupStatus['x_guide']
  ready: boolean
}) {
  return (
    <div className="rounded-shenzhou-sm border border-shenzhou-accent/25 bg-shenzhou-bg/40 p-3">
      <p className="text-xs font-medium text-shenzhou-accent">{guide.title}</p>
      <p className="mt-1 text-[11px] leading-5 text-shenzhou-text-muted">{guide.without_it}</p>
      <p className="mt-2 text-[11px] font-medium text-shenzhou-text">有它的好处</p>
      <ul className="mt-1 grid gap-1 text-[11px] leading-5 text-shenzhou-text-muted">
        {guide.benefits.map((item) => (
          <li key={item}>· {item}</li>
        ))}
      </ul>
      <p className="mt-2 text-[11px] font-medium text-shenzhou-text">怎么配置、去哪里配</p>
      <ol className="mt-1 grid gap-1 text-[11px] leading-5 text-shenzhou-text-muted">
        {guide.steps.map((item, index) => (
          <li key={item}>{index + 1}. {item}</li>
        ))}
      </ol>
      <p className="mt-2 text-[11px] text-shenzhou-text-soft">{guide.where}</p>
      <p className={`mt-2 inline-flex items-center gap-1 text-[11px] ${ready ? 'text-shenzhou-green' : 'text-shenzhou-text-muted'}`}>
        {ready ? <CheckCircle2 className="h-3.5 w-3.5" aria-hidden /> : <CircleAlert className="h-3.5 w-3.5" aria-hidden />}
        {ready ? 'X 应用凭证已保存，可到下方晨报设置里连接账号。' : '现在可以跳过 X，晨报照样能用 RSS、Bluesky 和 Hacker News。'}
      </p>
    </div>
  )
}

function SetupFieldInput({
  field,
  value,
  onChange,
}: {
  field: SetupField
  value: string
  onChange: (value: string) => void
}) {
  const label = (
    <span className="flex items-center justify-between gap-2 text-[11px] text-shenzhou-text-muted">
      <span>
        {field.label}
        {field.required ? <span className="text-shenzhou-red"> · 必填</span> : null}
        {field.optional ? <span className="text-shenzhou-text-soft"> · 可选</span> : null}
      </span>
      {field.docs_url ? (
        <a href={field.docs_url} target="_blank" rel="noreferrer" className="inline-flex items-center gap-0.5 text-[10px] text-shenzhou-accent">
          申请入口<ExternalLink className="h-3 w-3" aria-hidden />
        </a>
      ) : null}
    </span>
  )

  if (field.type === 'boolean') {
    return (
      <label className="grid gap-1">
        {label}
        <span className="flex min-h-9 items-center gap-2 text-xs text-shenzhou-text">
          <input
            type="checkbox"
            checked={value === 'true'}
            onChange={(event) => onChange(event.target.checked ? 'true' : 'false')}
          />
          {field.help}
        </span>
      </label>
    )
  }

  if (field.type === 'select') {
    return (
      <label className="grid gap-1">
        {label}
        <select
          aria-label={field.label}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          className="min-h-9 rounded-shenzhou-sm border border-shenzhou-border bg-shenzhou-card px-2 text-xs text-shenzhou-text"
        >
          {field.options.map((option) => (
            <option key={option.value} value={option.value}>{option.label}</option>
          ))}
        </select>
        {field.help ? <span className="text-[10px] leading-4 text-shenzhou-text-soft">{field.help}</span> : null}
      </label>
    )
  }

  return (
    <label className="grid gap-1">
      {label}
      <input
        aria-label={field.label}
        type={field.type === 'password' ? 'password' : field.type === 'number' ? 'number' : 'text'}
        value={value}
        placeholder={field.secret && field.configured ? '已保存，留空表示不改' : field.placeholder}
        min={field.min_value ?? undefined}
        max={field.max_value ?? undefined}
        step={field.step ?? undefined}
        onChange={(event) => onChange(event.target.value)}
        className="min-h-9 rounded-shenzhou-sm border border-shenzhou-border bg-shenzhou-card px-2 text-xs text-shenzhou-text"
        autoComplete="off"
      />
      {field.help ? <span className="text-[10px] leading-4 text-shenzhou-text-soft">{field.help}</span> : null}
    </label>
  )
}
