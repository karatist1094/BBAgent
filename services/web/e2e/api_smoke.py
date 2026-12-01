"""Run from services/web with python -m e2e.api_smoke."""
import os

from fastapi.testclient import TestClient

os.environ["BBAGENT_DB"] = ":memory:"
os.environ.pop("BBAGENT_KAFKA", None)

from backend.app import DB, app


def main():
    client = TestClient(app)
    headers = {"X-CSRF-Token": client.get("/session").json()["csrf"]}

    def chat(message, key, continuation=None):
        response = client.post("/chat", headers=headers | {"Idempotency-Key": key},
                               json={"message": message, "continuation_id": continuation})
        assert response.status_code == 202, response.text
        return run(response.json()["run_id"])

    def run(run_id):
        return client.get("/runs/" + run_id).json()

    def payment(path, body, method="POST", expected=200):
        response = client.request(method, path, headers=headers, json=body)
        assert response.status_code == expected, response.text
        return response.json()

    def balance():
        return client.get("/session").json()["balance"]

    source = chat("Найди последнюю операцию ООО Альфа", "test-search")
    assert source["sources"][-1]["id"] == "20095193"
    draft = chat("Повтори последний платёж этому поставщику", "test-repeat", source["run_id"])
    assert draft["payment"]["amount"] == "840.50", draft
    assert chat("Повтори последний платёж этому поставщику", "test-repeat", source["run_id"])["run_id"] == draft["run_id"]
    path = "/payments/" + draft["payment"]["id"]
    version = {"version": 1}
    assert balance() == "3000.00"
    other = TestClient(app)
    assert other.get("/session").status_code == 200
    assert other.get("/runs/" + draft["run_id"]).status_code == 404
    assert client.post(path + "/challenge", json=version).status_code == 403
    token = payment(path + "/challenge", version)["token"]
    payment(path + "/confirm", version | {"token": token, "code": "000000"}, expected=422)
    assert balance() == "3000.00"
    token = payment(path + "/challenge", version)["token"]
    payment(path, version | {"purpose": "Оплата новой поставки"}, "PATCH")
    payment(path + "/confirm", version | {"token": token, "code": "420156"}, expected=409)
    version = {"version": 2}
    token = payment(path + "/challenge", version)["token"]
    confirmation = version | {"token": token, "code": "420156"}
    outcome = payment(path + "/confirm", confirmation)
    assert outcome["bank_status"] == "Принят банком"
    assert payment(path + "/confirm", confirmation) == outcome
    assert run(draft["run_id"])["trace"][-1]["operation"] == "POST /sign"
    assert balance() == "2159.50"
    cancelled = chat("Повтори последний платёж ООО Ромашка", "test-cancel")
    payment("/payments/" + cancelled["payment"]["id"] + "/cancel", {"version": 1})
    assert run(cancelled["run_id"])["status"] == "cancelled"
    assert balance() == "2159.50"
    for query, key, status in (
        ("500", "case-500", "failed"),
        ("Найди операцию у неизвестного", "case-empty", "clarify"),
        ("Переведи денег", "case-missing", "clarify"),
        ("Заплати ООО Ромашка -10", "case-negative", "clarify"),
        ("Заплати Агро 300", "case-ambiguous", "clarify"),
    ):
        result = chat(query, key)
        assert result["status"] == status, result
        reason = chat("Почему ты так решил?", key + "-why", result["run_id"])
        assert reason["trace"] == result["trace"]
    assert chat("Хватит ли денег к пятнице?", "test-forecast")["forecast"]["expected"] == "1459.50"
    with DB:
        DB.execute("UPDATE sessions SET can_sign=0 WHERE id=?", (client.cookies["bbagent"],))
    pending = chat("Повтори последний платёж ООО Ромашка", "test-role")
    payment("/payments/" + pending["payment"]["id"] + "/challenge", {"version": 1}, expected=403)
    print("BFF smoke passed")


if __name__ == "__main__":
    main()

