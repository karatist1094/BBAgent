package com.bbagent.agent.step.contract.validation;

import com.bbagent.agent.step.contract.StepResponse;
import jakarta.validation.ConstraintValidator;
import jakarta.validation.ConstraintValidatorContext;

public class ConsistentActionArgumentsValidator implements ConstraintValidator<ConsistentActionArguments, StepResponse> {

    @Override
    public boolean isValid(StepResponse value, ConstraintValidatorContext context) {
        if (value == null || value.getAction() == null || value.getArguments() == null) {
            return true;
        }
        if (value.getAction().matches(value.getArguments())) {
            return true;
        }
        context.disableDefaultConstraintViolation();
        context.buildConstraintViolationWithTemplate(
                "arguments must match action '" + value.getAction().getValue() + "'"
        ).addPropertyNode("arguments").addConstraintViolation();
        return false;
    }
}
