package com.bbagent.agent.step.contract.validation;

import jakarta.validation.ConstraintValidator;
import jakarta.validation.ConstraintValidatorContext;

public class SupportedSchemaVersionValidator implements ConstraintValidator<SupportedSchemaVersion, Integer> {

    private static final int SUPPORTED_VERSION = 1;

    @Override
    public boolean isValid(Integer value, ConstraintValidatorContext context) {
        return value == null || value == SUPPORTED_VERSION;
    }
}
