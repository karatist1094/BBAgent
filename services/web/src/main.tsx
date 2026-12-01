import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

type Session = { csrf: string; demo: boolean; can_sign: boolean; balance: string | null };
type Payment = {
  id: string; version: number; recipient: string; account: string; purpose: string;
  amount: string; fee: string; total: string; currency: string;
  document_id?: string; min_balance?: string;
};
type MxReceipt = { id?: string; type?: string; message_type?: string; status?: string; at?: string; reason?: string; stage?: string; receipt_id?: string };
type ReconciliationEntry = { status: string; at?: string; note?: string };
type BankResult = {
  stage?: string; reason?: string; reason_code?: string; next_step?: string; reconciliation?: string;
  document_id?: string; display_status?: string; document_date?: string; signed_at?: string;
  bank_accepted_at?: string; settled_at?: string; credited_at?: string; returned_at?: string;
  receipts?: MxReceipt[]; mx_events?: MxReceipt[]; reconciliation_history?: ReconciliationEntry[];
};
type SourceItem = {
  id: string; type?: string; label?: string; recipient?: string; date?: string;
  amount?: string; currency?: string; purpose?: string; step_id?: string; operation?: string;
};
type ChoiceItem = { id?: string; label: string; message?: string };
type TraceStep = { step_id?: string; operation: string; outcome: string; status?: string; at?: string };
type Forecast = {
  currency: string; balance: string; incoming: string; outgoing: string; expected: string;
  horizon: string; balance_date?: string; target_date?: string;
  assumptions: string[]; gaps: string[]; sources?: string[];
};
type Run = {
  run_id: string; version: number; trace_id: string; message?: string; status: string; answer: string;
  bank_status?: string; document_date?: string; signed_at?: string; bank_accepted_at?: string;
  confirmed_at?: string; next_step?: string; balance?: string; payment?: Payment;
  bank_result?: BankResult;
  sources?: SourceItem[];
  choices?: ChoiceItem[];
  trace?: TraceStep[];
  forecast?: Forecast;
};
type Challenge = { token: string; demo_code?: string };

async function api<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await fetch(path, { ...init, credentials: 'same-origin' });
  if (!response.ok) {
    const data = await response.json().catch(() => ({}));
    throw new Error(typeof data.detail === 'string' ? data.detail : 'Не удалось выполнить запрос. Попробуйте ещё раз.');
  }
  return response.json();
}

function money(amount: string, currency = 'BYN') {
  return Number(amount).toLocaleString('ru-BY', { minimumFractionDigits: 2, maximumFractionDigits: 2 }) + ' ' + currency;
}

function formatTimestamp(value: string) {
  if (/^\d{2}\.\d{2}\.\d{4}(?:\s+\d{2}:\d{2}:\d{2})?$/.test(value.trim())) {
    return value.trim();
  }
  const parsed = new Date(value);
  if (Number.isNaN(parsed.getTime())) return value;
  return parsed.toLocaleString('ru-BY', { timeZone: 'Europe/Minsk' }) + ' (Минск)';
}

function mutate<T>(session: Session, path: string, body: object, method = 'POST', headers: Record<string, string> = {}) {
  return api<T>(path, {
    method,
    headers: {
      'Content-Type': 'application/json',
      'X-CSRF-Token': session.csrf,
      'X-Request-ID': crypto.randomUUID(),
      ...headers,
    },
    body: JSON.stringify(body),
  });
}

const prompts = [
  { icon: 'balance', label: 'Проверить баланс', message: 'Сколько денег на расчётном счёте?' },
  { icon: 'search', label: 'Найти операцию', message: 'Найди последнюю операцию с ООО Альфа' },
  { icon: 'repeat', label: 'Повторить платёж', message: 'Повтори последний платёж ООО Ромашка' },
  { icon: 'forecast', label: 'Рассчитать прогноз', message: 'Хватит ли денег к пятнице?' },
] as const;

const iconPaths = {
  balance: 'M3 7h16a2 2 0 0 1 2 2v10H5a2 2 0 0 1-2-2V7Zm0 0a2 2 0 0 1 2-2h13m3 7h-5v3h5',
  search: 'm16 16 4 4M18 11a7 7 0 1 1-14 0 7 7 0 0 1 14 0Z',
  repeat: 'M4 13v-2a5 5 0 0 1 5-5h10m-4-4 4 4-4 4m5 1v2a5 5 0 0 1-5 5H5m4-4-4 4 4 4',
  forecast: 'M4 4v16h16M8 15l4-4 3 2 5-6',
  send: 'M12 19V5m-6 6 6-6 6 6',
  mic: 'M12 3a3 3 0 0 0-3 3v6a3 3 0 0 0 6 0V6a3 3 0 0 0-3-3Zm-7 9a7 7 0 0 0 14 0M12 19v3',
  stop: 'M7 7h10v10H7z',
};

function Icon({ name }: { name: keyof typeof iconPaths }) {
  return <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={iconPaths[name]} />
  </svg>;
}

function PaymentCard({ run, payment, session, refresh }: { run: Run; payment: Payment; session: Session; refresh: () => Promise<void> }) {
  const [challenge, setChallenge] = useState<Challenge>();
  const [code, setCode] = useState('');
  const [purpose, setPurpose] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const challengeButton = useRef<HTMLButtonElement>(null);
  const editButton = useRef<HTMLButtonElement>(null);
  const confirmKey = useRef<{ version: number; token: string; code: string; key: string } | null>(null);
  const active = run.status === 'waiting_confirmation';
  const base = '/payments/' + encodeURIComponent(payment.id);
  const fields: [string, string][] = [
    ['Получатель', payment.recipient],
    ['Счёт', payment.account],
    ['Назначение', payment.purpose],
    ['Сумма', money(payment.amount, payment.currency)],
    ['Комиссия', money(payment.fee, payment.currency)],
    ...(payment.min_balance ? [['Неснижаемый остаток', money(payment.min_balance, payment.currency)] as [string, string]] : []),
  ];
  const documentDate = run.document_date ?? run.bank_result?.document_date;
  const signedAt = run.signed_at ?? run.bank_result?.signed_at;
  const bankAcceptedAt = run.bank_accepted_at ?? run.bank_result?.bank_accepted_at;
  const settledAt = run.bank_result?.settled_at;
  const creditedAt = run.bank_result?.credited_at;
  const returnedAt = run.bank_result?.returned_at;
  const nextStep = run.next_step ?? run.bank_result?.next_step;
  const mxReceipts = run.bank_result?.receipts ?? run.bank_result?.mx_events ?? [];
  const reconHistory = run.bank_result?.reconciliation_history ?? [];

  async function act(action: () => Promise<void>) {
    setBusy(true); setError('');
    try { await action(); } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  function closeChallenge() {
    setChallenge(undefined);
    setCode('');
  }

  useEffect(() => {
    if (error && active && !challenge) challengeButton.current?.focus();
  }, [error, active, challenge]);

  return <section className="payment" data-status={run.status} aria-label="Карточка платежа">
    <div className="cardhead"><strong>Платёж</strong><span className="status" role="status">{run.bank_status ?? (
      active ? 'Ждёт подтверждения' : run.status === 'cancelled' ? 'Отменён' : run.status === 'submitting' ? 'Обновляется' : run.status === 'failed' ? 'Отклонён' : 'Завершён'
    )}</span></div>
    <dl>{fields.map(([label, value]) => <React.Fragment key={label}><dt>{label}</dt><dd>{value}</dd></React.Fragment>)}
      <dt className="total">Итого</dt><dd className="total">{money(payment.total, payment.currency)}</dd></dl>
    {documentDate && <p className="hint">Дата документа: {formatTimestamp(documentDate)}</p>}
    {signedAt && <p className="hint">Подписан {formatTimestamp(signedAt)}</p>}
    {!signedAt && run.confirmed_at && <p className="hint">Ответ на подпись получен {formatTimestamp(run.confirmed_at)}</p>}
    {bankAcceptedAt && <p className="hint">Принят банком: {formatTimestamp(bankAcceptedAt)}</p>}
    {settledAt && <p className="hint">Расчёт BISS: {formatTimestamp(settledAt)}</p>}
    {creditedAt && <p className="hint">Зачислен: {formatTimestamp(creditedAt)}</p>}
    {returnedAt && <p className="hint">Возврат: {formatTimestamp(returnedAt)}</p>}
    {run.bank_result?.stage && <p className="hint">Этап: {run.bank_result.stage}</p>}
    {run.bank_result?.reconciliation && <p className="hint">Сверка: {run.bank_result.reconciliation}</p>}
    {run.bank_result?.reason && run.bank_result.reason !== run.answer && <p className="hint">{run.bank_result.reason}</p>}
    {nextStep && nextStep !== run.answer && <p className="hint">{nextStep}</p>}
    {(mxReceipts.length > 0 || reconHistory.length > 0) && <details className="mx-details">
      <summary>MX-квитанции и сверка</summary>
      {mxReceipts.length > 0 && <ul>{mxReceipts.map((item, idx) => <li key={item.id ?? item.receipt_id ?? idx}>
        <strong>{item.message_type ?? item.type ?? item.stage ?? 'MX'}</strong>
        {item.status && <span> · {item.status}</span>}
        {(item.id ?? item.receipt_id) && <code> ({item.id ?? item.receipt_id})</code>}
        {item.at && <span className="hint"> · {formatTimestamp(item.at)}</span>}
        {item.reason && <p className="hint">{item.reason}</p>}
      </li>)}</ul>}
      {reconHistory.length > 0 && <ul>{reconHistory.map((item, idx) => <li key={idx}>
        <strong>Сверка: {item.status}</strong>
        {item.at && <span className="hint"> · {formatTimestamp(item.at)}</span>}
        {item.note && <p className="hint">{item.note}</p>}
      </li>)}</ul>}
    </details>}
    {active && <div>
      {purpose !== undefined ? <form onSubmit={event => {
        event.preventDefault(); void act(async () => {
          await mutate(session, base, { version: payment.version, purpose }, 'PATCH', { 'Idempotency-Key': crypto.randomUUID() });
          setPurpose(undefined); setChallenge(undefined); await refresh();
        });
      }}>
        <label>Назначение платежа<input autoFocus required maxLength={200} value={purpose} onChange={event => setPurpose(event.target.value)} /></label>
        <div className="actions"><button disabled={busy}>Сохранить</button><button type="button" className="plain" disabled={busy} onClick={() => {
          setPurpose(undefined);
          requestAnimationFrame(() => editButton.current?.focus());
        }}>Назад</button></div>
      </form> : challenge ? <form onSubmit={event => {
        event.preventDefault(); void act(async () => {
          if (!confirmKey.current || confirmKey.current.version !== payment.version || confirmKey.current.token !== challenge.token || confirmKey.current.code !== code) {
            confirmKey.current = { version: payment.version, token: challenge.token, code, key: crypto.randomUUID() };
          }
          try {
            await mutate(session, base + '/confirm', { version: payment.version, token: challenge.token, code }, 'POST', { 'Idempotency-Key': confirmKey.current.key });
            confirmKey.current = null;
          } finally { closeChallenge(); }
          await refresh();
        });
      }}>
        <label>SMS-код<input autoFocus required inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} value={code} aria-describedby={challenge.demo_code ? 'otp-help-' + payment.id : undefined} onChange={event => setCode(event.target.value)} /></label>
        {challenge.demo_code && <p className="hint" id={'otp-help-' + payment.id}>Тестовый код: {challenge.demo_code}. Действует 3 минуты.</p>}
        <div className="actions"><button disabled={busy}>Подписать и отправить</button><button className="plain" type="button" disabled={busy} onClick={() => {
          closeChallenge();
          requestAnimationFrame(() => challengeButton.current?.focus());
        }}>Назад</button></div>
      </form> : <div className="actions">
        {session.can_sign && <button ref={challengeButton} disabled={busy} onClick={() => void act(async () => setChallenge(await mutate<Challenge>(session, base + '/challenge', { version: payment.version }, 'POST', { 'Idempotency-Key': crypto.randomUUID() })))}>Получить SMS-код</button>}
        <button className="plain" ref={editButton} disabled={busy} onClick={() => setPurpose(payment.purpose)}>Изменить</button>
        <button className="text-button" disabled={busy} onClick={() => void act(async () => { await mutate(session, base + '/cancel', { version: payment.version }, 'POST', { 'Idempotency-Key': crypto.randomUUID() }); await refresh(); })}>Отменить платёж</button>
      </div>}
      {!session.can_sign && <p className="hint">У вашей сессии нет права подписи.</p>}
    </div>}
    {error && <p role="alert" className="error">{error}</p>}
  </section>;
}

function App() {
  const [session, setSession] = useState<Session>();
  const [runs, setRuns] = useState<Run[]>([]);
  const [draft, setDraft] = useState('');
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const [historyState, setHistoryState] = useState<'loading' | 'ready' | 'error'>('loading');
  const [needsLogin, setNeedsLogin] = useState(false);
  const [redirectLogin, setRedirectLogin] = useState(false);
  const [username, setUsername] = useState('director');
  const [password, setPassword] = useState('');
  const [offline, setOffline] = useState<string[]>([]);
  const [dialogStart, setDialogStart] = useState(() => sessionStorage.getItem('bbagent-previous-run'));
  const [showHistory, setShowHistory] = useState(false);
  const [recording, setRecording] = useState(false);
  const [transcribing, setTranscribing] = useState(false);
  const [requestingMicrophone, setRequestingMicrophone] = useState(false);
  const mediaRecorder = useRef<MediaRecorder | null>(null);
  const microphone = useRef<MediaStream | null>(null);
  const recordingTimeout = useRef<number | undefined>(undefined);
  const retry = useRef<{ message: string; continuation?: string; key: string }>(null);
  const feed = useRef<HTMLElement>(null);
  const latestTurn = useRef<HTMLElement>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  const firstInDialog = runs.findIndex(run => run.run_id === dialogStart) + 1;
  const latest = runs.slice(firstInDialog).at(-1)?.run_id;
  const visibleRuns = showHistory ? runs : runs.slice(firstInDialog);

  useEffect(() => () => {
    window.clearTimeout(recordingTimeout.current);
    if (mediaRecorder.current) mediaRecorder.current.onstop = null;
    microphone.current?.getTracks().forEach(track => track.stop());
  }, []);

  function merge(next: Run) {
    setRuns(old => old.some(run => run.run_id === next.run_id)
      ? old.map(run => run.run_id === next.run_id && run.version <= next.version ? { ...run, ...next } : run)
      : [...old, next]);
  }

  async function refresh(id: string) { merge(await api<Run>('/runs/' + id)); }

  async function loadHistory() {
    setHistoryState('loading');
    try {
      const history = await api<Run[]>('/runs');
      setRuns(current => {
        const merged = new Map(history.map(run => [run.run_id, run]));
        for (const run of current) {
          if ((merged.get(run.run_id)?.version ?? -1) <= run.version) merged.set(run.run_id, run);
        }
        return [...merged.values()];
      });
      setHistoryState('ready');
    } catch {
      setHistoryState('error');
    }
  }

  async function loadSession() {
    setError('');
    try {
      const response = await fetch('/session', { credentials: 'same-origin' });
      if (response.status === 401) {
        const details = await response.json().catch(() => ({}));
        setRedirectLogin(details.code === 'OIDC_LOGIN_REQUIRED');
        setNeedsLogin(true);
        return;
      }
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(typeof data.detail === 'string' ? data.detail : 'Не удалось открыть сессию.');
      }
      const currentSession = (await response.json()) as Session;
      setNeedsLogin(false);
      setSession(currentSession);
      await loadHistory();
    } catch (e) { setError((e as Error).message); }
  }

  async function login() {
    if (busy || !username.trim() || !password) return;
    setBusy(true); setError('');
    try {
      const currentSession = await api<Session>('/auth/login', {
        method: 'POST',
        headers: { 'Content-Type': 'application/json' },
        body: JSON.stringify({ username: username.trim(), password }),
      });
      setNeedsLogin(false);
      setPassword('');
      setSession(currentSession);
      await loadHistory();
    } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  useEffect(() => { void loadSession(); }, []);

  const subscriptions = useRef(new Map<string, EventSource>());
  useEffect(() => {
    const open = subscriptions.current;
    const pending = runs.filter(run => ['working', 'submitting', 'waiting_confirmation'].includes(run.status));
    for (const [id, stream] of open) {
      if (!pending.some(run => run.run_id === id)) { stream.close(); open.delete(id); }
    }
    for (const run of pending) {
      if (open.has(run.run_id)) continue;
      const stream = new EventSource('/runs/' + run.run_id + '/events?after=' + run.version);
      stream.addEventListener('RunUpdated', event => {
        try { merge(JSON.parse(event.data)); } catch { /* ignore malformed SSE payload */ }
      });
      stream.onerror = () => setOffline(old => old.includes(run.run_id) ? old : [...old, run.run_id]);
      stream.onopen = () => {
        void refresh(run.run_id).then(() => setOffline(old => old.filter(id => id !== run.run_id))).catch(() => {});
      };
      open.set(run.run_id, stream);
    }
  }, [runs]);
  useEffect(() => () => subscriptions.current.forEach(stream => stream.close()), []);
  useLayoutEffect(() => {
    if (!feed.current || !latestTurn.current) return;
    feed.current.scrollTop += latestTurn.current.getBoundingClientRect().top -
      feed.current.getBoundingClientRect().top - 16;
  }, [latest]);

  function startDialog() {
    if (!latest) return;
    sessionStorage.setItem('bbagent-previous-run', latest);
    setDialogStart(latest);
    setShowHistory(false);
    setDraft('');
    setError('');
    retry.current = null;
    composer.current?.focus();
  }

  async function toggleVoiceRecording() {
    if (!session || busy || transcribing || requestingMicrophone) return;
    if (recording && mediaRecorder.current) {
      mediaRecorder.current.stop();
      return;
    }
    if (!navigator.mediaDevices?.getUserMedia || typeof MediaRecorder === 'undefined') {
      setError('Голосовой ввод не поддерживается в этом браузере.');
      return;
    }
    setError('');
    setRequestingMicrophone(true);
    try {
      const stream = await navigator.mediaDevices.getUserMedia({ audio: true });
      microphone.current = stream;
      const mimeType = ['audio/webm', 'audio/mp4', 'audio/ogg'].find(type => MediaRecorder.isTypeSupported(type));
      const recorder = mimeType ? new MediaRecorder(stream, { mimeType }) : new MediaRecorder(stream);
      const chunks: Blob[] = [];
      recorder.ondataavailable = event => {
        if (event.data.size > 0) chunks.push(event.data);
      };
      recorder.onstop = () => {
        window.clearTimeout(recordingTimeout.current);
        stream.getTracks().forEach(track => track.stop());
        microphone.current = null;
        mediaRecorder.current = null;
        setRecording(false);
        const blob = new Blob(chunks, { type: recorder.mimeType || chunks[0]?.type || 'audio/webm' });
        if (blob.size === 0) {
          setError('Запись пуста. Попробуйте ещё раз.');
          return;
        }
        const form = new FormData();
        form.append('file', blob, 'voice');
        setTranscribing(true);
        void api<{ text: string; language: string; duration_ms: number }>('/api/voice/transcribe', {
          method: 'POST',
          headers: { 'X-CSRF-Token': session.csrf, 'X-Request-ID': crypto.randomUUID() },
          body: form,
        }).then(result => {
          const text = result.text.trim();
          if (text) {
            setDraft(prev => (prev.trim() ? `${prev.trim()} ${text}` : text).slice(0, 4000));
            composer.current?.focus();
          } else {
            setError('Речь не распознана. Попробуйте записать ещё раз.');
          }
        }).catch(e => {
          setError((e as Error).message);
        }).finally(() => {
          setTranscribing(false);
        });
      };
      mediaRecorder.current = recorder;
      recorder.start();
      recordingTimeout.current = window.setTimeout(() => {
        if (recorder.state === 'recording') recorder.stop();
      }, 59_000);
      setRecording(true);
    } catch {
      microphone.current?.getTracks().forEach(track => track.stop());
      microphone.current = null;
      mediaRecorder.current = null;
      setError('Не удалось получить доступ к микрофону.');
    } finally {
      setRequestingMicrophone(false);
    }
  }

  async function send(message: string, parent?: string) {
    if (!session || busy || recording || requestingMicrophone || transcribing || !message.trim()) return;
    const independentRequest = prompts.some(prompt => prompt.message === message) ||
      /^(сколько денег|проверь баланс|спиши|списать|удали|заплати|оплати|переведи)(?:\s|[?!.]|$)/iu.test(message.trim());
    const continuation = parent ?? (independentRequest ? undefined : latest);
    if (!retry.current || retry.current.message !== message || retry.current.continuation !== continuation) {
      retry.current = { message, continuation, key: crypto.randomUUID() };
    }
    setBusy(true); setError('');
    try {
      const result = await mutate<{ run_id: string }>(session, '/chat', { message, continuation_id: continuation }, 'POST', { 'Idempotency-Key': retry.current.key });
      await refresh(result.run_id); retry.current = null; setDraft('');
    } catch (e) { setError((e as Error).message); setDraft(message); }
    finally { setBusy(false); }
  }

  if (!session) {
    return <main className="session-screen">
      {needsLogin && redirectLogin ? <section className="login-box" aria-labelledby="login-title">
        <h1 id="login-title">Вход в бизнес-банк</h1>
        <button type="button" className="confirm" onClick={() => window.location.assign('/auth/start')}>Войти через банк</button>
      </section> : needsLogin ? <form className="login-box" aria-labelledby="login-title" onSubmit={event => { event.preventDefault(); void login(); }}>
        <h1 id="login-title">Вход в бизнес-банк</h1>
        <label>Логин<input value={username} readOnly={busy} onChange={event => { setUsername(event.target.value); setError(''); }} autoComplete="username" /></label>
        <label>Пароль<input type="password" value={password} readOnly={busy} onChange={event => { setPassword(event.target.value); setError(''); }} autoComplete="current-password" /></label>
        {error && <p className="error" role="alert">{error}</p>}
        <button type="submit" className="confirm" disabled={busy || !username.trim() || !password}>{busy ? 'Входим…' : 'Войти'}</button>
      </form> : error ? <div className="login-box">
        <p className="error" role="alert">{error}</p>
        <button className="text-button" onClick={() => void loadSession()}>Повторить загрузку</button>
      </div> : <p role="status">Проверяем сессию…</p>}
    </main>;
  }

  const latestBalance = [...runs].reverse().find(run => run.balance)?.balance ?? session.balance;
  return <div className="layout">
    <header className="app-bar">
      <div>
        <h1>Банковский помощник</h1>
        {session.demo && <span className="hint">Демо-режим</span>}
      </div>
      {latestBalance != null && <div className="account" aria-live="polite">
        <span className="hint">Расчётный счёт</span>
        <strong>{money(latestBalance)}</strong>
      </div>}
    </header>
    <main className="workspace">
      <aside className="sidebar" aria-labelledby="quick-requests">
        <h2 id="quick-requests">Быстрые запросы</h2>
        <div className="prompts">{prompts.map(({ icon, label, message }) =>
          <button className="prompt" disabled={busy} key={label} onClick={() => void send(message)}>
            <Icon name={icon} /><span>{label}</span>
          </button>)}</div>
      </aside>
      {!!runs.length && <div className="conversation-actions">
        <button className="text-button" disabled={!latest || busy} onClick={startDialog}>Новый диалог</button>
        {!!firstInDialog && <button className="text-button" aria-expanded={showHistory} aria-controls="conversation" onClick={() => setShowHistory(value => !value)}>
          {showHistory ? 'Скрыть историю' : 'Показать историю'}
        </button>}
      </div>}
      <section id="conversation" className="feed" ref={feed} aria-label="Переписка" tabIndex={0}>
        {historyState === 'error' && <div role="alert">Не удалось загрузить историю диалога. <button className="text-button" onClick={() => void loadHistory()}>Повторить загрузку</button></div>}
        {historyState === 'loading' && <p role="status">Загружаем историю…</p>}
        {historyState === 'ready' && !visibleRuns.length && <div className="welcome"><p>Запросы и результаты появятся здесь.</p></div>}
        {visibleRuns.map(run => <article key={run.run_id} className="turn" ref={run.run_id === latest ? latestTurn : null}>
          {run.message && <p className="user-message">{run.message}</p>}
          <div className="answer">
            {(!run.payment || run.answer !== run.bank_status) && <p aria-live="polite">{run.answer}</p>}
            {!run.payment && run.next_step && run.next_step !== run.answer && <p className="hint">{run.next_step}</p>}
            {offline.includes(run.run_id) && ['working', 'submitting', 'waiting_confirmation'].includes(run.status) && <small role="status">Восстанавливаем соединение…</small>}
            {!!run.choices?.length && <div className="choices" role="group" aria-label="Варианты выбора">{run.choices.map((choice, idx) =>
              <button className="plain choice" disabled={busy} key={choice.id ?? choice.label ?? idx} onClick={() => void send(choice.message ?? choice.label, run.run_id)}>
                <span>{choice.label}</span>
                {choice.id && !choice.label.includes(choice.id) && <code className="choice-id">{choice.id}</code>}
              </button>)}</div>}
            {run.sources?.map((source, idx) => <details className="source" key={source.id ?? idx}>
              <summary>
                {source.label ?? `${source.type === 'document' || !source.type ? 'Документ' : source.type} ${source.id}`}
                {source.date ? ` · ${source.date}` : ''}
              </summary>
              {(source.recipient || source.amount != null) && <p>
                {source.recipient ?? ''}{source.recipient && source.amount != null ? ' · ' : ''}
                {source.amount != null ? money(source.amount, source.currency ?? 'BYN') : ''}
              </p>}
              {source.purpose && <p>{source.purpose}</p>}
              {(source.operation || source.step_id) && <p className="hint">
                {source.operation && <span>Операция: {source.operation} </span>}
                {source.step_id && <button type="button" className="text-button source-link" onClick={() => {
                  const traceDetails = document.getElementById('trace-' + run.run_id) as HTMLDetailsElement | null;
                  if (traceDetails) traceDetails.open = true;
                  document.getElementById(`step-${run.run_id}-${source.step_id}`)?.scrollIntoView({ behavior: 'smooth', block: 'nearest' });
                }}>Шаг {source.step_id}</button>}
              </p>}
            </details>)}
            {run.forecast && <section className="payment forecast" aria-label="Прогноз остатка">
              <div className="cardhead"><strong>Прогноз остатка</strong><span className="hint">{run.forecast.horizon}</span></div>
              {(run.forecast.balance_date || run.forecast.target_date) && <p className="hint">
                {run.forecast.balance_date && <>Остаток на {run.forecast.balance_date}</>}
                {run.forecast.balance_date && run.forecast.target_date && ' · '}
                {run.forecast.target_date && <>Горизонт до {run.forecast.target_date}</>}
              </p>}
              <dl>
                {([['Остаток', run.forecast.balance], ['Поступления', run.forecast.incoming], ['Списания', run.forecast.outgoing], ['Прогноз', run.forecast.expected]]).map(([label, value]) =>
                  <React.Fragment key={label}><dt>{label}</dt><dd>{money(value, run.forecast!.currency)}</dd></React.Fragment>)}
              </dl>
              {run.forecast.assumptions?.map(item => <p key={item}><b>Допущение.</b> {item}</p>)}
              {run.forecast.gaps?.map(item => <p key={item}><b>Не хватает данных.</b> {item}</p>)}
              {!!run.forecast.sources?.length && <p className="hint"><b>Источники прогноза:</b> {run.forecast.sources.join(', ')}</p>}
            </section>}
            {run.payment && <PaymentCard key={run.payment.id + ':' + run.payment.version} run={run} payment={run.payment} session={session} refresh={() => refresh(run.run_id)} />}
            {(!!run.trace?.length || (run.trace_id && ['working', 'submitting'].includes(run.status))) && <div className="explain">
              <details id={'trace-' + run.run_id} open={['working', 'submitting'].includes(run.status)}>
                <summary>Шаги запроса{run.trace?.length ? ` (${run.trace.length})` : ''}</summary>
                {!!run.trace?.length && <ol>{run.trace.map((step, index) => <li key={step.step_id ?? index} id={step.step_id ? `step-${run.run_id}-${step.step_id}` : undefined}>
                  <strong>{step.operation}{step.status ? ` [${step.status}]` : ''}{step.step_id ? ` (#${step.step_id})` : ''}</strong>
                  <span>{step.outcome}</span>
                  {step.at && <time dateTime={step.at}>{formatTimestamp(step.at)}</time>}
                </li>)}</ol>}
                <small>ID трассировки <code>{run.trace_id}</code></small>
              </details>
              <button className="plain" disabled={busy} onClick={() => void send('Почему ты так решил?', run.run_id)}>Почему?</button>
            </div>}
          </div>
        </article>)}
      </section>
      <footer>
        {error && <p className="error" role="alert">{error}</p>}
        {(busy || transcribing || recording || requestingMicrophone) && <p className="hint" role="status">
          {requestingMicrophone ? 'Ожидаем доступ к микрофону…' : recording ? 'Идёт запись голоса…' : transcribing ? 'Распознаём речь…' : 'Отправляем запрос…'}
        </p>}
        <form className="composer" onSubmit={event => { event.preventDefault(); void send(draft.trim()); }}>
          <textarea ref={composer} aria-label="Сообщение" maxLength={4000} rows={1} placeholder="Напишите банковский запрос" value={draft} onChange={event => setDraft(event.target.value)} onKeyDown={event => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void send(draft.trim()); }
          }} />
          <button
            type="button"
            className={recording ? 'mic-button recording' : 'mic-button'}
            disabled={busy || transcribing || requestingMicrophone}
            aria-label={recording ? 'Остановить запись' : 'Голосовой ввод'}
            onClick={() => void toggleVoiceRecording()}
          ><Icon name={recording ? 'stop' : 'mic'} /></button>
          <button type="submit" disabled={busy || recording || requestingMicrophone || transcribing || !draft.trim()} aria-label="Отправить"><Icon name="send" /></button>
        </form>
      </footer>
    </main>
  </div>;
}

createRoot(document.getElementById('root')!).render(<App />);

