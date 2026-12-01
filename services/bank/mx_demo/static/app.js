"use strict";

const byId = (id) => document.getElementById(id);
const paymentForm = byId("payment-form");
const signForm = byId("sign-form");
const session = { user: null, payment: null, stream: null, selection: 0, signKey: null, otpVersion: null };
const endpoint = (suffix = "") => "/api/demo/payments/" + session.payment.payment_id + suffix;
const labels = {
  DEBIT: "Списание в банке плательщика", CREDIT: "Зачисление в банке получателя",
  RETURN: "Возврат плательщику", REVERSAL: "Сторно списания",
};
const versionBody = () => ({draft_version: session.payment.draft_version});
const fields = (form) => Object.fromEntries(new FormData(form));
const time = (value) => value ? new Date(value).toLocaleString("ru-RU") : "—";

function tell(message) {
  const box = byId("feedback");
  box.textContent = message;
  box.hidden = !message;
}

async function request(path, {method = "GET", data, key} = {}) {
  const headers = {};
  if (data !== undefined) headers["Content-Type"] = "application/json";
  if (method !== "GET" && session.user) headers["X-CSRF-Token"] = session.user.csrf;
  if (key) headers["X-Idempotency-Key"] = key;
  const response = await fetch(path, {method, headers, body: data === undefined ? undefined : JSON.stringify(data)});
  if (response.status === 204) return null;
  const result = await response.json();
  if (!response.ok) {
    if (response.status === 401 && session.user) reset();
    throw new Error(result.message || "Запрос завершился ошибкой.");
  }
  return result;
}

function node(tag, value) {
  const element = document.createElement(tag);
  element.textContent = value;
  return element;
}

function populate(select, data, selected) {
  select.replaceChildren(...data.map(({value, label}) => new Option(label, value)));
  if (data.some(({value}) => value === selected)) select.value = selected;
}

function reset() {
  session.user = null;
  session.payment = null;
  session.stream?.close();
  session.selection += 1;
  byId("workspace").hidden = true;
  byId("card").hidden = true;
  byId("logout").hidden = true;
  byId("login-pane").hidden = false;
  hideConfirmation();
  byId("login-form").reset();
  paymentForm.reset();
}

function hideConfirmation() {
  session.otpVersion = null;
  session.signKey = null;
  signForm.reset();
  byId("sms-message").textContent = "";
  byId("sms-message").hidden = true;
}

async function loadInputs() {
  const inputs = await request("/api/demo/payment-inputs");
  populate(byId("account"), inputs.accounts.map((account) => ({
    value: account.iban, label: account.name + " · " + account.balance + " BYN",
  })), byId("account").value);
  populate(byId("recipient"), inputs.recipients.map((recipient) => ({
    value: recipient.id, label: recipient.name,
  })), byId("recipient").value || "regular");
}

async function loadRecent() {
  const payments = await request("/api/demo/payments?limit=8");
  byId("recent").replaceChildren(...(payments.length ? payments.map((payment) => {
    const item = node("li", "");
    const button = node("button", "#" + payment.document_id + " · " + payment.amount + " BYN · " + payment.display_status);
    button.className = "secondary";
    button.addEventListener("click", async () => {
      try {
        tell("");
        await selectPayment(payment.payment_id);
      } catch (error) {
        tell(error.message);
      }
    });
    item.append(button);
    return item;
  }) : [node("li", "Платежей пока нет.")]));
}

function render(payment) {
  session.payment = payment;
  byId("card").hidden = false;
  byId("document-title").textContent = "Документ №" + payment.document_id;
  byId("status").textContent = payment.display_status;
  const draft = payment.status === "AWAITING_CONFIRMATION";
  if (!draft || (session.otpVersion && session.otpVersion !== payment.draft_version)) hideConfirmation();
  byId("otp").hidden = !draft || !session.user.can_sign;
  byId("sms").hidden = !draft || !session.user.can_sign || session.otpVersion === null;
  signForm.hidden = byId("sms").hidden;
  byId("edit").hidden = !draft;
  byId("cancel").hidden = !draft;
  byId("repeat").hidden = payment.status !== "CREDITED";
  byId("review-form").hidden = payment.status !== "ON_HOLD" || !session.user.can_sign;
  const document = payment.payment;
  const details = [
    ["Сумма", payment.amount + " " + payment.currency], ["Комиссия", "0.00 BYN"],
    ["Счёт списания", document.payer.iban], ["Получатель", document.recipient.name],
    ["Счёт получателя", document.recipient.iban], ["БИК получателя", document.recipient.bic],
    ["Назначение", document.purpose], ["Дата документа", payment.document_date],
    ["Подпись", time(payment.signed_at)], ["Приём АБС", time(payment.bank_accepted_at)],
    ["Расчёт в BISS", time(payment.settled_at)], ["Зачисление", time(payment.credited_at)],
    ["Возврат", time(payment.returned_at)], ["Сверка", {MATCHED: "Сошлась", PENDING: "Ожидается", EXCEPTION: "Есть расхождение"}[payment.reconciliation]],
    ["Trace ID", payment.trace_id],
  ];
  byId("details").replaceChildren(...details.flatMap(([label, value]) => [node("dt", label), node("dd", value)]));
  byId("messages").replaceChildren(...(payment.mx.length ? payment.mx.map((version) => {
    const item = node("li", "");
    const link = node("a", "Скачать " + version);
    link.href = endpoint("/mx/" + version);
    item.append(link);
    return item;
  }) : [node("li", "XML появится после подписи.")]));
  byId("bookings").replaceChildren(...(payment.bookings.length ? payment.bookings.map((item) =>
    node("li", labels[item.entry_type] + " · " + item.amount + " BYN · " + time(item.at))
  ) : [node("li", "Проводок пока нет.")]));
  if (!byId("explanation").hidden) explain();
}

function addEvent(event) {
  const payload = event.payload;
  const item = node("li", "");
  item.append(node("strong", payload.display_status), node("span", " · " + payload.stage + " · "));
  const stamp = node("time", time(event.timestamp));
  stamp.dateTime = event.timestamp;
  item.append(stamp);
  if (payload.reason) item.append(node("span", " · " + payload.reason));
  byId("timeline").append(item);
}

async function selectPayment(id) {
  const selection = ++session.selection;
  session.stream?.close();
  hideConfirmation();
  byId("explanation").hidden = true;
  const route = "/api/demo/payments/" + id;
  const [payment, events] = await Promise.all([request(route), request(route + "/event-history")]);
  if (session.selection !== selection) return;
  paymentForm.elements.payer_iban.value = payment.payment.payer.iban;
  paymentForm.elements.recipient_id.value = payment.recipient_id;
  paymentForm.elements.amount.value = payment.amount;
  paymentForm.elements.purpose.value = payment.payment.purpose;
  byId("timeline").replaceChildren();
  events.forEach(addEvent);
  render(payment);
  const cursor = events.at(-1)?.payload.state_version ?? 0;
  const stream = new EventSource(route + "/events?after=" + cursor);
  session.stream = stream;
  stream.addEventListener("message", async ({data}) => {
    if (session.selection !== selection) return;
    addEvent(JSON.parse(data));
    try {
      const current = await request(route);
      if (session.selection === selection && current.state_version >= session.payment.state_version) {
        render(current);
        await Promise.all([loadInputs(), loadRecent()]);
      }
    } catch (error) {
      tell(error.message);
    }
  });
}

function bind(id, event, task) {
  byId(id).addEventListener(event, async (input) => {
    input.preventDefault();
    const button = input.submitter || (event === "click" ? input.currentTarget : null);
    if (button) button.disabled = true;
    try {
      tell("");
      await task(input);
    } catch (error) {
      tell(error.message);
    } finally {
      if (button) button.disabled = false;
    }
  });
}

async function enter(user) {
  session.user = user;
  byId("login-pane").hidden = true;
  byId("workspace").hidden = false;
  byId("logout").hidden = false;
  await Promise.all([loadInputs(), loadRecent()]);
}

bind("login-form", "submit", async () => {
  const form = byId("login-form");
  const user = await request("/api/demo/session", {method: "POST", data: fields(form)});
  form.reset();
  await enter(user);
});
bind("logout", "click", async () => {
  await request("/api/demo/session", {method: "DELETE"});
  reset();
});
bind("payment-form", "submit", async () => {
  const draft = await request("/api/demo/payments", {method: "POST", data: fields(paymentForm), key: crypto.randomUUID()});
  await Promise.all([selectPayment(draft.payment_id), loadRecent()]);
});
bind("edit", "click", async () => {
  if (!paymentForm.reportValidity()) return;
  const draft = await request(endpoint("?version=" + session.payment.draft_version), {method: "PATCH", data: fields(paymentForm)});
  await selectPayment(draft.payment_id);
});
bind("cancel", "click", async () => {
  if (!window.confirm("Отменить черновик?")) return;
  render(await request(endpoint("/cancel"), {method: "POST", data: versionBody()}));
});
bind("otp", "click", async () => {
  const id = session.payment.payment_id;
  const version = session.payment.draft_version;
  await request(endpoint("/otp"), {method: "POST", data: versionBody()});
  if (session.payment?.payment_id !== id || session.payment.draft_version !== version) return;
  hideConfirmation();
  session.otpVersion = version;
  render(session.payment);
});
bind("sms", "click", async () => {
  const id = session.payment.payment_id;
  const {code} = await request(endpoint("/test-sms"), {method: "POST"});
  if (session.payment?.payment_id !== id) return;
  byId("sms-message").textContent = "Тестовое SMS · " + code;
  byId("sms-message").hidden = false;
  signForm.elements.code.focus();
});
bind("sign-form", "submit", async () => {
  const code = signForm.elements.code.value;
  if (!session.signKey || session.signKey.code !== code) session.signKey = {code, key: crypto.randomUUID()};
  const result = await request(endpoint("/sign"), {method: "POST", key: session.signKey.key, data: {
    ...versionBody(), signerId: session.user.user_id, signType: "OTP_SMS", signature: code,
  }});
  if (session.payment?.payment_id === result.payment_id && session.payment.state_version <= result.state_version) render(result);
});
bind("repeat", "click", async () => {
  const draft = await request("/api/demo/payments", {method: "POST", key: crypto.randomUUID(),
    data: {source_payment_id: session.payment.payment_id}});
  await Promise.all([selectPayment(draft.payment_id), loadRecent()]);
});
bind("review-form", "submit", async (event) => {
  const data = fields(byId("review-form"));
  data.approved = event.submitter?.value === "true";
  const result = await request(endpoint("/review"), {method: "POST", data});
  if (session.payment?.payment_id === result.payment_id && session.payment.state_version <= result.state_version) render(result);
  tell("Решение по тестовому документу записано.");
});
function explain() {
  const {display_status, stage, reason, next_step, trace_id} = session.payment;
  const text = byId("explanation");
  text.textContent = stage + " · " + [display_status + ".", reason, next_step, "Trace ID " + trace_id].filter(Boolean).join(" ");
  text.hidden = false;
}
bind("why", "click", explain);
request("/api/demo/session").then(enter).catch(() => reset());
