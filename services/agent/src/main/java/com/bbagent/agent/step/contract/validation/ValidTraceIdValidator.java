package com.bbagent.agent.step.contract.validation;

import jakarta.validation.ConstraintValidator;
import jakarta.validation.ConstraintValidatorContext;

import java.util.regex.Pattern;

public class ValidTraceIdValidator implements ConstraintValidator<ValidTraceId, String> {

    private static final Pattern TRACE_ID_PATTERN = Pattern.compile("^[A-Za-z0-9._:/-]{1,128}$");

    @Override
    public boolean isValid(String value, ConstraintValidatorContext context) {
        if (value == null) {
            return true;
        }
        return !value.isBlank() && TRACE_ID_PATTERN.matcher(value).matches();
    }
}
