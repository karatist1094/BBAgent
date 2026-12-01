package com.bbagent.agent.step.contract.validation;

import com.bbagent.agent.step.contract.BankReadArguments;
import com.bbagent.agent.step.contract.BankReadFilters;
import com.bbagent.agent.step.contract.BankReadOperation;
import jakarta.validation.ConstraintValidator;
import jakarta.validation.ConstraintValidatorContext;

public class ValidBankReadArgumentsValidator implements ConstraintValidator<ValidBankReadArguments, BankReadArguments> {

    @Override
    public boolean isValid(BankReadArguments value, ConstraintValidatorContext context) {
        if (value == null || value.getOperation() == null || value.getFilters() == null) {
            return true;
        }
        BankReadOperation operation = value.getOperation();
        BankReadFilters filters = value.getFilters();
        return switch (operation) {
            case GET_PAYMENT_STATUS -> requireNonBlank(
                    filters.getPaymentId(), "paymentId", "payment_id is required for get_payment_status", context);
            case FIND_COUNTERPARTY -> requireNonBlank(
                    filters.getQuery(), "query", "query is required for find_counterparty", context);
            case CALCULATE_FORECAST -> validateForecast(filters, context);
            case LIST_ACCOUNTS, GET_BALANCE, GET_TRANSACTIONS -> true;
        };
    }

    private boolean validateForecast(BankReadFilters filters, ConstraintValidatorContext context) {
        boolean valid = true;
        if (isBlank(filters.getCurrency())) {
            addViolation(context, "currency", "currency is required for calculate_forecast");
            valid = false;
        }
        if (isBlank(filters.getTargetDate()) && filters.getHorizonDays() == null) {
            addViolation(context, "horizonDays", "either target_date or horizon_days is required for calculate_forecast");
            valid = false;
        }
        return valid;
    }

    private boolean requireNonBlank(
            String fieldValue, String propertyName, String message, ConstraintValidatorContext context) {
        if (!isBlank(fieldValue)) {
            return true;
        }
        addViolation(context, propertyName, message);
        return false;
    }

    private boolean isBlank(String value) {
        return value == null || value.isBlank();
    }

    private void addViolation(ConstraintValidatorContext context, String propertyName, String message) {
        context.disableDefaultConstraintViolation();
        context.buildConstraintViolationWithTemplate(message)
                .addPropertyNode("filters")
                .addPropertyNode(propertyName)
                .addConstraintViolation();
    }
}
