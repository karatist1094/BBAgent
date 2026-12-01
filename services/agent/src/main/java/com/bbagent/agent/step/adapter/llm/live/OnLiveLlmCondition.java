package com.bbagent.agent.step.adapter.llm.live;

import org.springframework.context.annotation.Condition;
import org.springframework.context.annotation.ConditionContext;
import org.springframework.core.env.Environment;
import org.springframework.core.env.Profiles;
import org.springframework.core.type.AnnotatedTypeMetadata;

import java.util.Locale;

public class OnLiveLlmCondition implements Condition {

    @Override
    public boolean matches(ConditionContext context, AnnotatedTypeMetadata metadata) {
        Environment environment = context.getEnvironment();
        String provider = environment.getProperty("agent.llm.provider");
        if (provider != null && !provider.isBlank()) {
            String normalized = provider.trim().toLowerCase(Locale.ROOT);
            return !"fake".equals(normalized);
        }
        return !environment.acceptsProfiles(Profiles.of("fake", "test"));
    }
}
