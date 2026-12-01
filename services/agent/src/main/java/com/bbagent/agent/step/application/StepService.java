package com.bbagent.agent.step.application;

import com.bbagent.agent.step.application.context.PromptContextBuilder;
import com.bbagent.agent.step.contract.StepRequest;
import com.bbagent.agent.step.contract.StepResponse;
import com.bbagent.agent.step.application.port.LlmClient;
import lombok.RequiredArgsConstructor;

@RequiredArgsConstructor
public class StepService {

    private final PromptContextBuilder prompts;
    private final LlmClient llm;
    private final StepDecisionValidator decisions;

    public StepResponse decide(StepRequest request) {
        return decisions.validate(request, llm.generate(prompts.build(request)));
    }
}
