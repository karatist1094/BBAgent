import React, { useEffect, useLayoutEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

type Session = { csrf: string; demo: boolean; can_sign: boolean; balance: string | null };
type Payment = { id: string; version: number; recipient: string; account: string; purpose: string; amount: string; fee: string; total: string; currency: string };
type BankResult = { stage?: string; reason?: string; next_step?: string; reconciliation?: string };
type Run = {
  run_id: string; version: number; trace_id: string; message?: string; status: string; answer: string;
  bank_status?: string; signed_at?: string; confirmed_at?: string; balance?: string; payment?: Payment;
  bank_result?: BankResult;
  sources?: { id: string; recipient: string; date: string; amount: string; currency: string; purpose: string }[];
  choices?: { label: string; message: string }[];
  trace?: { operation: string; outcome: string; at?: string }[];
  forecast?: { currency: string; balance: string; incoming: string; outgoing: string; expected: string; horizon: string; assumptions: string[]; gaps: string[] };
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

function mutate<T>(session: Session, path: string, body: object, method = 'POST', headers = {}) {
  return api<T>(path, { method, headers: { 'Content-Type': 'application/json', 'X-CSRF-Token': session.csrf, ...headers }, body: JSON.stringify(body) });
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
  const active = run.status === 'waiting_confirmation';
  const base = '/payments/' + encodeURIComponent(payment.id);
  const fields = [['Получатель', payment.recipient], ['Счёт', payment.account], ['Назначение', payment.purpose],
    ['Сумма', money(payment.amount, payment.currency)], ['Комиссия', money(payment.fee, payment.currency)]];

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
    {run.signed_at && <p className="hint">Подписан {new Date(run.signed_at).toLocaleString('ru-BY', { timeZone: 'Europe/Minsk' })} (Минск)</p>}
    {!run.signed_at && run.confirmed_at && <p className="hint">Ответ на подпись получен {new Date(run.confirmed_at).toLocaleString('ru-BY', { timeZone: 'Europe/Minsk' })} (Минск)</p>}
    {run.bank_result?.reason && run.bank_result.reason !== run.answer && <p className="hint">{run.bank_result.reason}</p>}
    {run.bank_result?.next_step && run.bank_result.next_step !== run.answer && <p className="hint">{run.bank_result.next_step}</p>}
    {active && <div>
      {purpose !== undefined ? <form onSubmit={event => {
        event.preventDefault(); void act(async () => {
          await mutate(session, base, { version: payment.version, purpose }, 'PATCH');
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
          try { await mutate(session, base + '/confirm', { version: payment.version, token: challenge.token, code }); }
          finally { closeChallenge(); }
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
        {session.can_sign && <button ref={challengeButton} disabled={busy} onClick={() => void act(async () => setChallenge(await mutate<Challenge>(session, base + '/challenge', { version: payment.version })))}>Получить SMS-код</button>}
        <button className="plain" ref={editButton} disabled={busy} onClick={() => setPurpose(payment.purpose)}>Изменить</button>
        <button className="text-button" disabled={busy} onClick={() => void act(async () => { await mutate(session, base + '/cancel', { version: payment.version }); await refresh(); })}>Отменить платёж</button>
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
  const [needsLogin, setNeedsLogin] = useState(false);
  const [username, setUsername] = useState('director');
  const [password, setPassword] = useState('');
  const [offline, setOffline] = useState<string[]>([]);
  const [dialogStart, setDialogStart] = useState(() => sessionStorage.getItem('bbagent-previous-run'));
  const [showHistory, setShowHistory] = useState(false);
  const retry = useRef<{ message: string; continuation?: string; key: string }>(null);
  const feed = useRef<HTMLElement>(null);
  const latestTurn = useRef<HTMLElement>(null);
  const composer = useRef<HTMLTextAreaElement>(null);
  const firstInDialog = runs.findIndex(run => run.run_id === dialogStart) + 1;
  const latest = runs.slice(firstInDialog).at(-1)?.run_id;
  const visibleRuns = showHistory ? runs : runs.slice(firstInDialog);

  function merge(next: Run) {
    setRuns(old => old.some(run => run.run_id === next.run_id)
      ? old.map(run => run.run_id === next.run_id && run.version <= next.version ? { ...run, ...next } : run)
      : [...old, next]);
  }

  async function refresh(id: string) { merge(await api<Run>('/runs/' + id)); }

  async function loadSession() {
    setError('');
    try {
      const response = await fetch('/session', { credentials: 'same-origin' });
      if (response.status === 401) {
        setNeedsLogin(true);
        return;
      }
      if (!response.ok) {
        const data = await response.json().catch(() => ({}));
        throw new Error(typeof data.detail === 'string' ? data.detail : 'Не удалось открыть сессию.');
      }
      const currentSession = (await response.json()) as Session;
      setRuns(await api<Run[]>('/runs'));
      setNeedsLogin(false);
      setSession(currentSession);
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
      setRuns(await api<Run[]>('/runs'));
      setNeedsLogin(false);
      setPassword('');
      setSession(currentSession);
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

  async function send(message: string, continuation = latest) {
    if (!session || busy || !message.trim()) return;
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
      {needsLogin ? <form className="login-box" aria-labelledby="login-title" onSubmit={event => { event.preventDefault(); void login(); }}>
        <h1 id="login-title">Вход в бизнес-банк</h1>
        <label>Логин<input value={username} readOnly={busy} onChange={event => setUsername(event.target.value)} autoComplete="username" /></label>
        <label>Пароль<input type="password" value={password} readOnly={busy} onChange={event => setPassword(event.target.value)} autoComplete="current-password" /></label>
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
        {!visibleRuns.length && <div className="welcome"><p>Запросы и результаты появятся здесь.</p></div>}
        {visibleRuns.map(run => <article key={run.run_id} className="turn" ref={run.run_id === latest ? latestTurn : null}>
          {run.message && <p className="user-message">{run.message}</p>}
          <div className="answer">
            {(!run.payment || run.answer !== run.bank_status) && <p aria-live="polite">{run.answer}</p>}
            {offline.includes(run.run_id) && ['working', 'submitting', 'waiting_confirmation'].includes(run.status) && <small role="status">Восстанавливаем соединение…</small>}
            {run.choices?.map(choice => <button className="plain choice" disabled={busy} key={choice.label} onClick={() => void send(choice.message, run.run_id)}>{choice.label}</button>)}
            {run.sources?.map(source => <details className="source" key={source.id}><summary>Документ {source.id} · {source.date}</summary>
              <p>{source.recipient} · {money(source.amount, source.currency)}</p><p>{source.purpose}</p></details>)}
            {run.forecast && <section className="payment forecast" aria-label="Прогноз остатка"><div className="cardhead"><strong>Прогноз остатка</strong><span className="hint">{run.forecast.horizon}</span></div><dl>
              {([['Остаток', run.forecast.balance], ['Поступления', run.forecast.incoming], ['Списания', run.forecast.outgoing], ['Прогноз', run.forecast.expected]]).map(([label, value]) =>
                <React.Fragment key={label}><dt>{label}</dt><dd>{money(value, run.forecast!.currency)}</dd></React.Fragment>)}</dl>
              {run.forecast.assumptions.map(item => <p key={item}><b>Допущение.</b> {item}</p>)}
              {run.forecast.gaps.map(item => <p key={item}><b>Не хватает данных.</b> {item}</p>)}
            </section>}
            {run.payment && <PaymentCard key={run.payment.id + ':' + run.payment.version} run={run} payment={run.payment} session={session} refresh={() => refresh(run.run_id)} />}
            {!!run.trace?.length && <div className="explain"><details><summary>Шаги запроса</summary><ol>{run.trace.map((step, index) => <li key={index}><strong>{step.operation}</strong><span>{step.outcome}</span>
              {step.at && <time dateTime={step.at}>{new Date(step.at).toLocaleString('ru-BY', { timeZone: 'Europe/Minsk' })} (Минск)</time>}</li>)}</ol>
              <small>ID трассировки <code>{run.trace_id}</code></small></details>
              <button className="plain" disabled={busy} onClick={() => void send('Почему ты так решил?', run.run_id)}>Почему?</button></div>}
          </div>
        </article>)}
      </section>
      <footer>
        {error && <p className="error" role="alert">{error}</p>}
        {busy && <p className="hint" role="status">Отправляем запрос…</p>}
        <form className="composer" onSubmit={event => { event.preventDefault(); void send(draft.trim()); }}>
          <textarea ref={composer} aria-label="Сообщение" maxLength={4000} rows={1} placeholder="Напишите банковский запрос" value={draft} onChange={event => setDraft(event.target.value)} onKeyDown={event => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void send(draft.trim()); }
          }} />
          <button type="submit" disabled={busy || !draft.trim()} aria-label="Отправить"><Icon name="send" /></button>
        </form>
      </footer>
    </main>
  </div>;
}

createRoot(document.getElementById('root')!).render(<App />);

