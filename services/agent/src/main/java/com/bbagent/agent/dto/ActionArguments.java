package com.bbagent.agent.dto;

public sealed interface ActionArguments
        permits BankReadArguments,
                DraftArguments,
                SearchRulesArguments,
                ClarifyArguments,
                AnswerArguments,
                CancelDraftArguments {
}
