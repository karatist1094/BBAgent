package com.bbagent.agent.step.contract.validation;

import jakarta.validation.ConstraintValidator;
import jakarta.validation.ConstraintValidatorContext;

import java.time.LocalDate;
import java.time.format.DateTimeFormatter;
import java.time.format.DateTimeParseException;
import java.time.format.ResolverStyle;

public class ValidIsoDateValidator implements ConstraintValidator<ValidIsoDate, String> {

    private static final DateTimeFormatter STRICT_ISO_DATE =
            DateTimeFormatter.ISO_LOCAL_DATE.withResolverStyle(ResolverStyle.STRICT);

    @Override
    public boolean isValid(String value, ConstraintValidatorContext context) {
        if (value == null) {
            return true;
        }
        if (value.length() != 10) {
            return false;
        }
        try {
            LocalDate.parse(value, STRICT_ISO_DATE);
            return true;
        } catch (DateTimeParseException ex) {
            return false;
        }
    }
}
