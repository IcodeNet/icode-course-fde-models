"""Tests for step 6.5. Both batch APIs are played by recorded replies (recorded.json): no network, no key, no cost."""

import json

import pytest

from main import (
    ANTHROPIC_MODEL,
    DAY,
    MAX_TOKENS,
    POLL_SECONDS,
    POLLS,
    ROUTES,
    TRIAGE,
    BatchNotEnded,
    Done,
    NotDone,
    anthropic_outcomes,
    anthropic_requests,
    openai_input_lines,
    openai_outcomes,
    overnight,
    recorded_anthropic,
    recorded_openai_output,
    wait_until_ended,
)

BATCH = "msgbatch_acme_recorded_01"
ALWAYS_RUNNING = {**ROUTES, f"GET /v1/messages/batches/{BATCH}": ["batch_in_progress"]}


# The requests.


def test_each_message_is_one_request_with_its_own_id_and_the_request_it_would_send_alone():
    requests = anthropic_requests(DAY[:2])
    assert [request["custom_id"] for request in requests] == ["msg-0001", "msg-0002"]
    assert requests[1]["params"] == {
        "model": ANTHROPIC_MODEL,
        "max_tokens": MAX_TOKENS,
        "system": TRIAGE,
        "messages": [{"role": "user", "content": DAY[1].text}],
    }


def test_the_batch_is_sent_as_one_request():
    client, sent = recorded_anthropic(ROUTES)
    overnight(client, DAY, lambda seconds: None)
    created = [request for request in sent if request.method == "POST"]
    assert len(created) == 1 and len(json.loads(created[0].content)["requests"]) == len(DAY)


# Polling.


def test_the_batch_is_polled_until_it_ends_with_a_wait_between_asks():
    client, sent = recorded_anthropic(ROUTES)
    waits: list[float] = []
    batch = wait_until_ended(client, BATCH, waits.append)
    assert batch.processing_status == "ended"
    assert waits == [POLL_SECONDS, POLL_SECONDS]  # three asks, and a wait before each after the first
    assert len(sent) == 3


def test_a_batch_that_never_ends_stops_after_the_last_poll():
    client, sent = recorded_anthropic(ALWAYS_RUNNING)
    waits: list[float] = []
    with pytest.raises(BatchNotEnded, match=f"{BATCH} has not ended after 4 polls"):
        wait_until_ended(client, BATCH, waits.append, polls=4, every=1)
    assert (len(sent), waits) == (4, [1, 1, 1])


def test_the_overnight_job_polls_for_at_most_twelve_hours():
    assert POLLS * POLL_SECONDS == 12 * 60 * 60


# Results, by custom id.


def results():
    # The SDK asks for the batch first, to find its results_url, then reads the JSONL file there.
    client, _ = recorded_anthropic({**ROUTES, f"GET /v1/messages/batches/{BATCH}": ["batch_ended"]})
    return list(client.messages.batches.results(BATCH))


def test_results_are_matched_by_custom_id_not_by_position():
    assert [item.custom_id for item in results()] != [message.id for message in DAY[:4]]  # out of order on purpose
    outcomes = anthropic_outcomes(results())
    assert outcomes["msg-0001"] == Done("Urgent: a guest has no hot water.")
    assert outcomes["msg-0003"] == Done("Urgent: water on a corridor floor is a safety risk.")


def test_a_result_that_did_not_succeed_is_not_done_and_says_why():
    outcomes = anthropic_outcomes(results())
    assert outcomes["msg-0002"] == NotDone("errored: invalid_request_error")
    assert outcomes["msg-0004"] == NotDone("expired")


def test_a_reply_that_succeeded_but_was_cut_off_refused_or_empty_is_not_done():
    outcomes = anthropic_outcomes(results())
    assert outcomes["msg-0005"] == NotDone("stopped: max_tokens")
    assert outcomes["msg-0007"] == NotDone("stopped: refusal")
    assert outcomes["msg-0008"] == NotDone("the reply holds no draft")


def test_every_message_of_the_day_gets_an_outcome_even_one_with_no_result():
    client, _ = recorded_anthropic(ROUTES)
    outcomes = overnight(client, DAY, lambda seconds: None)
    assert list(outcomes) == [message.id for message in DAY]
    assert outcomes["msg-0006"] == NotDone("no result")
    assert sum(isinstance(outcome, Done) for outcome in outcomes.values()) == 2


def test_when_the_polls_run_out_every_message_is_not_done_and_nothing_escapes():
    client, _ = recorded_anthropic(ALWAYS_RUNNING)
    outcomes = overnight(client, DAY, lambda seconds: None)
    assert outcomes == {message.id: NotDone("the batch had not ended") for message in DAY}


# The OpenAI batch: its input file, and its output file read by custom id.


def test_the_openai_input_file_is_one_responses_request_per_line_with_its_custom_id():
    lines = [json.loads(line) for line in openai_input_lines(DAY[:2]).splitlines()]
    assert [line["custom_id"] for line in lines] == ["msg-0001", "msg-0002"]
    assert {line["url"] for line in lines} == {"/v1/responses"}


IDS = [message.id for message in DAY]


def openai_files():
    return recorded_openai_output("openai_output"), recorded_openai_output("openai_errors")


def test_openai_lines_from_both_files_are_matched_by_custom_id_and_every_submitted_id_has_an_outcome():
    assert openai_outcomes(IDS, *openai_files()) == {
        "msg-0001": Done("Urgent: a guest has no hot water."),
        "msg-0002": Done("Routine: a late check-out request."),
        "msg-0003": NotDone("status 500"),
        "msg-0004": NotDone("error: batch_expired"),
        "msg-0005": NotDone("incomplete: max_output_tokens"),
        "msg-0006": NotDone("refused"),
        "msg-0007": NotDone("the reply holds no draft"),
        "msg-0008": NotDone("no result"),
    }


def test_only_the_ids_that_were_sent_get_an_outcome():
    assert list(openai_outcomes(IDS[:2], *openai_files())) == IDS[:2]


def test_the_error_file_holds_the_failures_and_must_be_read_too():
    output, errors = openai_files()
    assert "msg-0003" not in output and "msg-0003" in errors
    assert openai_outcomes(IDS, output, "").get("msg-0003") == NotDone("no result")


def test_an_id_in_neither_file_is_not_done():
    output, errors = openai_files()
    assert openai_outcomes([*IDS, "msg-0099"], output, errors).get("msg-0099") == NotDone("no result")


def test_blank_lines_in_the_files_are_skipped():
    output, errors = openai_files()
    assert openai_outcomes(IDS, "\n" + output + "\n\n", "\n" + errors) == openai_outcomes(IDS, output, errors)
