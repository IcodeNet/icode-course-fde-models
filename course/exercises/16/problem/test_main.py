"""Tests for step 1.4. The model is played by recorded replies (recorded.json): no network, no API key, no cost."""

import json

import anthropic
import pytest

from main import (
    ANTHROPIC_MODEL,
    INSTRUCTIONS,
    MAX_TOKENS,
    OPENAI_MODEL,
    TURNS,
    MessagesConversation,
    ResponsesConversation,
    recorded_anthropic,
    recorded_openai,
    recorded_transport,
)

ANSWERS = [
    "Hello, breakfast on Sunday starts at 7:30 in the river room.",
    "On Monday it starts at 7:00.",
    "Yes, parking is free for guests staying at the hotel.",
]


def body(request) -> dict:
    return json.loads(request.content)


def assistant(text: str) -> dict:
    return {"role": "assistant", "content": [{"type": "text", "text": text}]}


def user(text: str) -> dict:
    return {"role": "user", "content": text}


# MessagesConversation: we keep the history, and send it whole.


def test_the_first_turn_sends_one_user_message():
    client, sent = recorded_anthropic()
    reply = MessagesConversation(client).say(TURNS[0])
    assert reply.text == ANSWERS[0]
    assert body(sent[0]) == {
        "model": ANTHROPIC_MODEL,
        "max_tokens": MAX_TOKENS,
        "system": INSTRUCTIONS,
        "messages": [user(TURNS[0])],
    }


def test_every_turn_sends_every_earlier_turn_and_reply_once():
    client, sent = recorded_anthropic()
    conversation = MessagesConversation(client)
    for turn in TURNS:
        conversation.say(turn)
    assert body(sent[2])["messages"] == [
        user(TURNS[0]),
        assistant(ANSWERS[0]),
        user(TURNS[1]),
        assistant(ANSWERS[1]),
        user(TURNS[2]),
    ]


def test_the_turns_alternate_between_the_guest_and_the_model():
    client, sent = recorded_anthropic()
    conversation = MessagesConversation(client)
    for turn in TURNS:
        conversation.say(turn)
    roles = [message["role"] for message in body(sent[2])["messages"]]
    assert roles == ["user", "assistant", "user", "assistant", "user"]


def test_the_history_ends_with_the_last_reply():
    client, _ = recorded_anthropic()
    conversation = MessagesConversation(client)
    for turn in TURNS:
        conversation.say(turn)
    assert len(conversation.history) == 2 * len(TURNS)
    assert conversation.history[-1]["role"] == "assistant"


def test_the_system_prompt_goes_with_every_turn():
    client, sent = recorded_anthropic()
    conversation = MessagesConversation(client)
    for turn in TURNS:
        conversation.say(turn)
    assert all(body(request)["system"] == INSTRUCTIONS for request in sent)


def test_what_we_send_grows_with_every_turn_and_so_do_the_input_tokens():
    client, sent = recorded_anthropic()
    conversation = MessagesConversation(client)
    replies = [conversation.say(turn) for turn in TURNS]
    sizes = [len(request.content) for request in sent]
    assert sizes == sorted(sizes) and len(set(sizes)) == len(sizes)
    assert [reply.input_tokens for reply in replies] == [60, 95, 131]


# ResponsesConversation: the provider keeps the history; we name the previous response.


def test_the_first_turn_names_no_previous_response():
    client, sent = recorded_openai()
    reply = ResponsesConversation(client).say(TURNS[0])
    assert reply.text == ANSWERS[0]
    assert body(sent[0]) == {
        "model": OPENAI_MODEL,
        "instructions": INSTRUCTIONS,
        "input": TURNS[0],
        "max_output_tokens": MAX_TOKENS,
        "store": True,
    }


def test_each_later_turn_sends_only_its_own_text_and_the_previous_responses_id():
    client, sent = recorded_openai()
    conversation = ResponsesConversation(client)
    for turn in TURNS:
        conversation.say(turn)
    assert body(sent[1]) == {
        "model": OPENAI_MODEL,
        "instructions": INSTRUCTIONS,
        "input": TURNS[1],
        "max_output_tokens": MAX_TOKENS,
        "store": True,
        "previous_response_id": "resp_acme_recorded_21",
    }
    assert body(sent[2])["previous_response_id"] == "resp_acme_recorded_22"
    assert body(sent[2])["input"] == TURNS[2]


def test_the_instructions_go_with_every_turn_because_they_are_not_carried_over():
    client, sent = recorded_openai()
    conversation = ResponsesConversation(client)
    for turn in TURNS:
        conversation.say(turn)
    assert all(body(request)["instructions"] == INSTRUCTIONS for request in sent)


def test_every_turn_is_stored_so_the_next_one_can_continue_from_it():
    client, sent = recorded_openai()
    conversation = ResponsesConversation(client)
    for turn in TURNS:
        conversation.say(turn)
    assert all(body(request)["store"] is True for request in sent)


def test_the_conversation_keeps_the_last_responses_id():
    client, _ = recorded_openai()
    conversation = ResponsesConversation(client)
    for turn in TURNS:
        conversation.say(turn)
    assert conversation.previous_id == "resp_acme_recorded_23"


def test_we_send_less_each_turn_and_the_model_still_reads_more():
    client, sent = recorded_openai()
    conversation = ResponsesConversation(client)
    replies = [conversation.say(turn) for turn in TURNS]
    assert all(len(request.content) < 1000 for request in sent)
    assert [reply.input_tokens for reply in replies] == [58, 92, 127]


def test_the_two_ways_give_the_same_answers():
    anthropic_client, _ = recorded_anthropic()
    openai_client, _ = recorded_openai()
    ours, theirs = MessagesConversation(anthropic_client), ResponsesConversation(openai_client)
    assert [ours.say(turn).text for turn in TURNS] == [theirs.say(turn).text for turn in TURNS] == ANSWERS


def test_a_turn_whose_call_fails_leaves_the_history_as_it_was():
    http_client, sent = recorded_transport("messages_turn_1", "messages_overloaded", "messages_turn_2")
    client = anthropic.Anthropic(api_key="test-key-not-real", http_client=http_client, max_retries=0)
    conversation = MessagesConversation(client)
    conversation.say(TURNS[0])
    with pytest.raises(anthropic.OverloadedError):
        conversation.say(TURNS[1])
    assert len(conversation.history) == 2 and conversation.history[-1]["role"] == "assistant"
    conversation.say(TURNS[1])
    assert body(sent[2])["messages"] == [user(TURNS[0]), assistant(ANSWERS[0]), user(TURNS[1])]
