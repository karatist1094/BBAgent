package com.bbagent.agent.dto.validation;

import com.bbagent.agent.dto.HistoryRole;
import jakarta.validation.ConstraintValidator;
import jakarta.validation.ConstraintValidatorContext;

public class ValidHistoryRoleValidator implements ConstraintValidator<ValidHistoryRole, String> {

    @Override
    public boolean isValid(String value, ConstraintValidatorContext context) {
        return value == null || HistoryRole.findByValue(value).isPresent();
    }
}
