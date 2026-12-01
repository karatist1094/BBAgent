package com.bbagent.agent.step.contract;

public sealed interface ActionArguments
        permits BankReadArguments,
                DraftArguments,
                SearchRulesArguments,
                ClarifyArguments,
                AnswerArguments,
                CancelDraftArguments {
}
