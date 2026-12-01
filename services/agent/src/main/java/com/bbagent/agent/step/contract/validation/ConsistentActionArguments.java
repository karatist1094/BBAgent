package com.bbagent.agent.step.contract.validation;

import jakarta.validation.Constraint;
import jakarta.validation.Payload;

import java.lang.annotation.Documented;
import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;

@Documented
@Constraint(validatedBy = ConsistentActionArgumentsValidator.class)
@Target(ElementType.TYPE)
@Retention(RetentionPolicy.RUNTIME)
public @interface ConsistentActionArguments {

    String message() default "arguments type does not match selected action";

    Class<?>[] groups() default {};

    Class<? extends Payload>[] payload() default {};
}
