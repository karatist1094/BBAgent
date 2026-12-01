import React, { useEffect, useRef, useState } from 'react';
import { createRoot } from 'react-dom/client';
import './style.css';

type Session = { csrf: string; demo: boolean; can_sign: boolean; balance: string | null };
type Payment = { id: string; version: number; recipient: string; account: string; purpose: string; amount: string; fee: string; total: string; currency: string };
type Run = {
  run_id: string; version: number; trace_id: string; message?: string; status: string; answer: string;
  bank_status?: string; signed_at?: string; confirmed_at?: string; balance?: string; payment?: Payment;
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
  { icon: 'balance', label: 'Проверить баланс', description: 'Доступный остаток на счёте', message: 'Сколько денег на расчётном счёте?' },
  { icon: 'search', label: 'Найти операцию', description: 'Поиск по контрагенту', message: 'Найди последнюю операцию с ООО Ромашка' },
  { icon: 'repeat', label: 'Повторить платёж', description: 'Черновик по прошлым реквизитам', message: 'Повтори последний платёж ООО Ромашка' },
  { icon: 'forecast', label: 'Рассчитать прогноз', description: 'Остаток с учётом будущих списаний', message: 'Хватит ли денег к пятнице?' },
] as const;

const iconPaths = {
  balance: 'M3 7h16a2 2 0 0 1 2 2v10H5a2 2 0 0 1-2-2V7Zm0 0a2 2 0 0 1 2-2h13m3 7h-5v3h5',
  search: 'm16 16 4 4M18 11a7 7 0 1 1-14 0 7 7 0 0 1 14 0Z',
  repeat: 'M4 13v-2a5 5 0 0 1 5-5h10m-4-4 4 4-4 4m5 1v2a5 5 0 0 1-5 5H5m4-4-4 4 4 4',
  forecast: 'M4 4v16h16M8 15l4-4 3 2 5-6',
  arrow: 'M5 12h14m-5-5 5 5-5 5',
  chat: 'M21 11.5a7.5 7.5 0 0 1-7.5 7.5H4l2.2-3.7A7.5 7.5 0 0 1 12.5 4h1a7.5 7.5 0 0 1 7.5 7.5ZM9 11.5h8',
  route: 'M7 6h10M7 12h10M7 18h10M4 6h.01M4 12h.01M4 18h.01',
  shield: 'M12 22s7-3 7-10V5l-7-3-7 3v7c0 7 7 10 7 10Zm-3-10 2 2 4-4',
  send: 'M12 19V5m-6 6 6-6 6 6',
};

function Icon({ name }: { name: keyof typeof iconPaths }) {
  return <svg className="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="1.65" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
    <path d={iconPaths[name]} />
  </svg>;
}

function RunDetails({ run }: { run?: Run }) {
  return <aside className="run-details" aria-label="Последний запрос">
    <h2><Icon name="route" />Последний запрос</h2>
    {!run ? <p className="detail-empty">После ответа здесь появятся шаги, по которым можно проверить результат.</p> : <>
      {run.message && <p className="detail-query">{run.message}</p>}
      {run.trace?.length ? <ol className="timeline">
        {run.trace.map((step, index) => <li key={index}><strong>{step.operation}</strong><span>{step.outcome}</span></li>)}
      </ol> : <p className="detail-empty">{run.status === 'working' ? 'Первые шаги появятся после ответа сервиса.' : 'Для этого запроса шаги пока недоступны.'}</p>}
      {!!run.trace?.length && <div className="trace-reference"><span>ID трассировки</span><code>{run.trace_id}</code></div>}
    </>}
  </aside>;
}

function PaymentCard({ run, payment, session, refresh }: { run: Run; payment: Payment; session: Session; refresh: () => Promise<void> }) {
  const [challenge, setChallenge] = useState<Challenge>();
  const [code, setCode] = useState('');
  const [purpose, setPurpose] = useState<string>();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState('');
  const active = run.status === 'waiting_confirmation';
  const base = '/payments/' + encodeURIComponent(payment.id);
  const fields = [['Получатель', payment.recipient], ['Счёт', payment.account], ['Назначение', payment.purpose],
    ['Сумма', money(payment.amount, payment.currency)], ['Комиссия', money(payment.fee, payment.currency)]];

  async function act(action: () => Promise<void>) {
    setBusy(true); setError('');
    try { await action(); } catch (e) { setError((e as Error).message); }
    finally { setBusy(false); }
  }

  return <section className="payment" data-status={run.status} aria-label="Карточка платежа">
    <div className="cardhead"><strong>Платёж</strong><span className="status">{run.bank_status ?? (
      active ? 'Ждёт подтверждения' : run.status === 'cancelled' ? 'Отменён' : run.status === 'submitting' ? 'Обновляется' : run.status === 'failed' ? 'Отклонён' : 'Завершён'
    )}</span></div>
    <dl>{fields.map(([label, value]) => <React.Fragment key={label}><dt>{label}</dt><dd>{value}</dd></React.Fragment>)}
      <dt className="total">Итого</dt><dd className="total">{money(payment.total, payment.currency)}</dd></dl>
    {run.signed_at && <p className="hint">Подписан {new Date(run.signed_at).toLocaleString('ru-BY', { timeZone: 'Europe/Minsk' })} (Минск)</p>}
    {!run.signed_at && run.confirmed_at && <p className="hint">Ответ на подпись получен {new Date(run.confirmed_at).toLocaleString('ru-BY', { timeZone: 'Europe/Minsk' })} (Минск)</p>}
    {active && <div>
      {purpose !== undefined ? <form onSubmit={event => {
        event.preventDefault(); void act(async () => {
          await mutate(session, base, { version: payment.version, purpose }, 'PATCH');
          setPurpose(undefined); setChallenge(undefined); await refresh();
        });
      }}>
        <label>Назначение платежа<input required maxLength={200} value={purpose} onChange={event => setPurpose(event.target.value)} /></label>
        <div className="actions"><button disabled={busy}>Сохранить</button><button type="button" className="plain" onClick={() => setPurpose(undefined)}>Назад</button></div>
      </form> : challenge ? <form onSubmit={event => {
        event.preventDefault(); void act(async () => {
          try { await mutate(session, base + '/confirm', { version: payment.version, token: challenge.token, code }); }
          finally { setChallenge(undefined); setCode(''); await refresh(); }
        });
      }}>
        <label>SMS-код<input required inputMode="numeric" autoComplete="one-time-code" pattern="[0-9]{6}" maxLength={6} value={code} onChange={event => setCode(event.target.value)} /></label>
        {challenge.demo_code && <p className="hint">Тестовый код: {challenge.demo_code}. Действует 3 минуты.</p>}
        <div className="actions"><button disabled={busy}>Подписать и отправить</button><button className="plain" type="button" onClick={() => setChallenge(undefined)}>Назад</button></div>
      </form> : <div className="actions">
        {session.can_sign && <button disabled={busy} onClick={() => void act(async () => setChallenge(await mutate<Challenge>(session, base + '/challenge', { version: payment.version })))}>Получить SMS-код</button>}
        <button className="plain" disabled={busy} onClick={() => setPurpose(payment.purpose)}>Изменить</button>
        <button className="plain" disabled={busy} onClick={() => void act(async () => { await mutate(session, base + '/cancel', { version: payment.version }); await refresh(); })}>Отменить платёж</button>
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
  const [offline, setOffline] = useState<string[]>([]);
  const retry = useRef<{ message: string; continuation?: string; key: string }>(null);
  const feed = useRef<HTMLElement>(null);

  function merge(next: Run) {
    setRuns(old => old.some(run => run.run_id === next.run_id)
      ? old.map(run => run.run_id === next.run_id && run.version <= next.version ? { ...run, ...next } : run)
      : [...old, next]);
  }

  async function refresh(id: string) { merge(await api<Run>('/runs/' + id)); }

  useEffect(() => {
    void (async () => {
      try {
        setSession(await api<Session>('/session'));
        setRuns(await api<Run[]>('/runs'));
      } catch (e) { setError((e as Error).message); }
    })();
  }, []);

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
      stream.addEventListener('RunUpdated', event => merge(JSON.parse(event.data)));
      stream.onerror = () => setOffline(old => old.includes(run.run_id) ? old : [...old, run.run_id]);
      stream.onopen = () => {
        void refresh(run.run_id).then(() => setOffline(old => old.filter(id => id !== run.run_id))).catch(() => {});
      };
      open.set(run.run_id, stream);
    }
  }, [runs]);
  useEffect(() => () => subscriptions.current.forEach(stream => stream.close()), []);
  useEffect(() => { if (feed.current) feed.current.scrollTop = feed.current.scrollHeight; }, [runs.length]);

  async function send(message: string, continuation = runs.at(-1)?.run_id) {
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

  const latestBalance = [...runs].reverse().find(run => run.balance)?.balance ?? session?.balance;
  return <div className={runs.length ? "layout has-runs" : "layout"}>
    <aside className="sidebar">
      <div className="brand"><span className="mark" aria-hidden="true">B</span><div><strong>BBAgent</strong><small>Бизнес-банк</small></div></div>
      <div className="account">
        <span><Icon name="balance" /> Расчётный счёт</span>
        <strong>{latestBalance != null ? money(latestBalance) : '—'}</strong>
        <small>{session?.demo ? 'Демонстрационные данные' : 'Доступный остаток'}</small>
      </div>
      <nav aria-label="Быстрые запросы"><h2>Быстрые запросы</h2>{prompts.map(({ icon, label, message }) =>
        <button className="navbutton" disabled={!session || busy} key={label} onClick={() => void send(message)}>
          <Icon name={icon} /><span>{label}</span>
        </button>)}</nav>
      <div className="permission"><Icon name="shield" /><span>{!session ? 'Проверяем сессию' : session.can_sign ? 'Доступна подпись платежей' : 'Подпись платежей недоступна'}</span></div>
    </aside>
    <main>
      <header>
        <div className="heading"><Icon name="chat" /><h1>Банковский помощник</h1></div>
        {session && <span className="channel"><i />{session.demo ? 'Демо-режим' : 'Рабочая сессия'}</span>}
      </header>
      <div className="workspace">
      <section className="feed" ref={feed} aria-label="Переписка">
        {!runs.length && <div className="welcome">
          <h2>Что нужно сделать?</h2>
          <p>Проверьте счёт, найдите операцию или подготовьте платёж по прошлым реквизитам.</p>
          <div className="welcome-prompts">{prompts.map(({ icon, label, description, message }) =>
            <button className="prompt" aria-label={label} disabled={!session || busy} key={label} onClick={() => void send(message)}>
              <span className="prompt-icon"><Icon name={icon} /></span>
              <span><strong>{label}</strong><small>{description}</small></span>
              <Icon name="arrow" />
            </button>
          )}</div>
        </div>}
        {runs.map(run => <article key={run.run_id} className="turn">
          {run.message && <p className="user-message">{run.message}</p>}
          <div className="assistant-message"><span className="avatar" aria-hidden="true"><Icon name="chat" /></span><div className="answer">
            <p aria-live="polite">{run.answer}</p>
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
            {run.payment && session && <PaymentCard key={run.payment.id + ':' + run.payment.version} run={run} payment={run.payment} session={session} refresh={() => refresh(run.run_id)} />}
            {!!run.trace?.length && <div className="explain"><details><summary>Шаги и источники</summary><ol>{run.trace.map((step, index) => <li key={index}><b>{step.operation}</b> {step.outcome}</li>)}</ol><small>Trace ID <code>{run.trace_id}</code></small></details>
              <button className="plain" disabled={busy} onClick={() => void send('Почему ты так решил?', run.run_id)}>Почему?</button></div>}
          </div></div>
        </article>)}
      </section>
      <RunDetails run={runs.at(-1)} />
      <footer>
        {error && <p className="error" role="alert">{error}</p>}
        <form className="composer" onSubmit={event => { event.preventDefault(); void send(draft.trim()); }}>
          <textarea aria-label="Сообщение" maxLength={4000} rows={1} placeholder="Напишите, что нужно сделать…" value={draft} onChange={event => setDraft(event.target.value)} onKeyDown={event => {
            if (event.key === 'Enter' && !event.shiftKey && !event.nativeEvent.isComposing) { event.preventDefault(); void send(draft.trim()); }
          }} />
          <button type="submit" disabled={!session || busy || !draft.trim()} aria-label="Отправить"><Icon name="send" /></button>
        </form>
        <small>Платежи отправляются после вашей подписи.</small>
      </footer>
      </div>
    </main>
  </div>;
}

createRoot(document.getElementById('root')!).render(<App />);

