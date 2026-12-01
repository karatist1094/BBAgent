package com.bbagent.agent.step.contract.validation;

import com.bbagent.agent.step.contract.Observation;
import jakarta.validation.ConstraintValidator;
import jakarta.validation.ConstraintValidatorContext;

import java.util.HashSet;
import java.util.List;
import java.util.Set;

public class UniqueObservationIdsValidator implements ConstraintValidator<UniqueObservationIds, List<Observation>> {

    @Override
    public boolean isValid(List<Observation> observations, ConstraintValidatorContext context) {
        if (observations == null) {
            return true;
        }
        Set<String> seen = new HashSet<>();
        for (Observation observation : observations) {
            if (observation == null || observation.getId() == null) {
                continue;
            }
            if (!seen.add(observation.getId())) {
                return false;
            }
        }
        return true;
    }
}
