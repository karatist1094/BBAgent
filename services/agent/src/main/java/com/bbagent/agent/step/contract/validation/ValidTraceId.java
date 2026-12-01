package com.bbagent.agent.step.contract.validation;

import jakarta.validation.Constraint;
import jakarta.validation.Payload;

import java.lang.annotation.Documented;
import java.lang.annotation.ElementType;
import java.lang.annotation.Retention;
import java.lang.annotation.RetentionPolicy;
import java.lang.annotation.Target;

@Documented
@Constraint(validatedBy = ValidTraceIdValidator.class)
@Target({ElementType.FIELD, ElementType.PARAMETER})
@Retention(RetentionPolicy.RUNTIME)
public @interface ValidTraceId {

    String message() default "must not be blank and must match ^[A-Za-z0-9._:/-]{1,128}$";

    Class<?>[] groups() default {};

    Class<? extends Payload>[] payload() default {};
}
