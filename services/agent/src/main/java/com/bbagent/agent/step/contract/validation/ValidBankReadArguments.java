package com.bbagent.agent.step.contract.validation;

import jakarta.validation.Constraint;
import jakarta.validation.Payload;

import java.lang.annotation.Documented;
import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;

@Documented
@Constraint(validatedBy = ValidBankReadArgumentsValidator.class)
@Target(ElementType.TYPE)
@Retention(RetentionPolicy.RUNTIME)
public @interface ValidBankReadArguments {

    String message() default "bank_read filters are invalid for operation";

    Class<?>[] groups() default {};

    Class<? extends Payload>[] payload() default {};
}
