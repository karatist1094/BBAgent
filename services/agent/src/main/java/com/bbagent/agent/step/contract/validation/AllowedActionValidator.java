package com.bbagent.agent.step.contract.validation;

import com.bbagent.agent.step.contract.ActionType;
import jakarta.validation.ConstraintValidator;
import jakarta.validation.ConstraintValidatorContext;

public class AllowedActionValidator implements ConstraintValidator<AllowedAction, String> {

    @Override
    public boolean isValid(String value, ConstraintValidatorContext context) {
        if (value == null) {
            return true;
        }
        if (ActionType.findByValue(value).isPresent()) {
            return true;
        }
        context.disableDefaultConstraintViolation();
        context.buildConstraintViolationWithTemplate(
                "action '" + value + "' is not supported by agent contract"
        ).addConstraintViolation();
        return false;
    }
}
