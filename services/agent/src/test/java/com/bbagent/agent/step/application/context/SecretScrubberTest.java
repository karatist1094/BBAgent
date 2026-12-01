package com.bbagent.agent.step.application.context;

import tools.jackson.databind.JsonNode;
import tools.jackson.databind.ObjectMapper;
import org.junit.jupiter.api.Test;

import static org.assertj.core.api.Assertions.assertThat;

class SecretScrubberTest {

    private final SecretScrubber scrubber = new SecretScrubber();
    private final ObjectMapper objectMapper = new ObjectMapper();

    @Test
    void identifiesStopListAndVariantSecretKeysWithoutFalsePositives() {
        assertThat(scrubber.isSecretKey("otp")).isTrue();
        assertThat(scrubber.isSecretKey("otp_code")).isTrue();
        assertThat(scrubber.isSecretKey("otpCode")).isTrue();
        assertThat(scrubber.isSecretKey("sms_code")).isTrue();
        assertThat(scrubber.isSecretKey("one_time_token")).isTrue();
        assertThat(scrubber.isSecretKey("confirm_token")).isTrue();
        assertThat(scrubber.isSecretKey("confirm_token_hash")).isTrue();
        assertThat(scrubber.isSecretKey("bank_key")).isTrue();
        assertThat(scrubber.isSecretKey("bank-api-key")).isTrue();
        assertThat(scrubber.isSecretKey("apiKey")).isTrue();
        assertThat(scrubber.isSecretKey("secret")).isTrue();
        assertThat(scrubber.isSecretKey("private_key")).isTrue();
        assertThat(scrubber.isSecretKey("signature")).isTrue();
        assertThat(scrubber.isSecretKey("hmacSignature")).isTrue();
        assertThat(scrubber.isSecretKey("pin")).isTrue();
        assertThat(scrubber.isSecretKey("password")).isTrue();
        assertThat(scrubber.isSecretKey("authorization")).isTrue();
        assertThat(scrubber.isSecretKey("X-Service-Token")).isTrue();

        assertThat(scrubber.isSecretKey(null)).isFalse();
        assertThat(scrubber.isSecretKey("   ")).isFalse();
        assertThat(scrubber.isSecretKey("signed_at")).isFalse();
        assertThat(scrubber.isSecretKey("signer_id")).isFalse();
        assertThat(scrubber.isSecretKey("bank_accepted_at")).isFalse();
        assertThat(scrubber.isSecretKey("shipping_address")).isFalse();
        assertThat(scrubber.isSecretKey("opinions")).isFalse();
        assertThat(scrubber.isSecretKey("payment_id")).isFalse();
        assertThat(scrubber.isSecretKey("account_id")).isFalse();
        assertThat(scrubber.isSecretKey("source_document_id")).isFalse();
    }

    @Test
    void recursivelyScrubsNestedJsonSecretsAndPreservesDomainFields() throws Exception {
        String rawJson = """
                {
                  "id": "obs1",
                  "otp": "482910",
                  "bank_key": "bk_live_111",
                  "draft": {
                    "draft_id": "draft_1",
                    "amount": "1500.00",
                    "signed_at": "2026-12-01T16:10:00+03:00",
                    "confirm_token": "ct_secret_222",
                    "nested": {
                      "private_key": "pk_secret_333",
                      "signature": "sig_444",
                      "currency": "BYN"
                    }
                  },
                  "items": [
                    {
                      "api_key": "ak_secret_555",
                      "purpose": "Аренда, otp=998877 и Bearer eyJhbGciOiJIUzI1NiJ9.payload.sig"
                    }
                  ]
                }
                """;

        JsonNode source = objectMapper.readTree(rawJson);
        JsonNode scrubbed = scrubber.scrubNode(source);
        String serialized = objectMapper.writeValueAsString(scrubbed);

        assertThat(serialized)
                .contains("\"id\":\"obs1\"")
                .contains("\"draft_id\":\"draft_1\"")
                .contains("\"amount\":\"1500.00\"")
                .contains("\"signed_at\":\"2026-12-01T16:10:00+03:00\"")
                .contains("\"currency\":\"BYN\"")
                .contains("Аренда")
                .doesNotContain("482910")
                .doesNotContain("bk_live_111")
                .doesNotContain("ct_secret_222")
                .doesNotContain("pk_secret_333")
                .doesNotContain("sig_444")
                .doesNotContain("ak_secret_555")
                .doesNotContain("998877")
                .doesNotContain("eyJhbGciOiJIUzI1NiJ9")
                .doesNotContain("\"otp\"")
                .doesNotContain("\"bank_key\"")
                .doesNotContain("\"confirm_token\"")
                .doesNotContain("\"private_key\"")
                .doesNotContain("\"signature\"")
                .doesNotContain("\"api_key\"");
    }

    @Test
    void scrubTextRemovesInlineSecretsAndPemBlocksWithoutCorruptingRussianText() {
        String text = "Оплата по договору №12 от 01.02.2026 на 1500.00 BYN; "
                + "otp_code=123456; bankKey=\"bk_secret_abc\"; "
                + "-----BEGIN PRIVATE KEY-----MIIEvQIBADAN-----END PRIVATE KEY-----";

        String scrubbed = scrubber.scrubText(text);

        assertThat(scrubbed)
                .contains("Оплата по договору №12 от 01.02.2026 на 1500.00 BYN")
                .doesNotContain("123456")
                .doesNotContain("bk_secret_abc")
                .doesNotContain("MIIEvQIBADAN")
                .doesNotContain("BEGIN PRIVATE KEY");
        assertThat(scrubber.scrubText(null)).isNull();
        assertThat(scrubber.scrubText("")).isEmpty();
    }
}
