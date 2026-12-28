"""Each lesson's tests catch the mistakes a learner is likely to make.

Every case copies a step's solution, plants one bug in its main.py, runs the step's own tests on the copy and expects
them to fail. A planted bug that the tests do not catch is a gap in the specification.
"""

import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

EXERCISES = Path(__file__).resolve().parents[1] / "course" / "exercises"
# A line of pytest's report for a test that failed on its own check (an assert, pytest.fail or pytest.raises), not
# on an exception from the code: "E   assert ...", "E   AssertionError: ..." or "E   Failed: ...".
CAUGHT = re.compile(r"^E\s+(assert\b|AssertionError\b|Failed:)", re.MULTILINE)
# Bugs written before that rule whose tests still catch them only by the exception the bug lets out. Each is a
# follow-up: make its step's test check the outcome (pytest.raises or pytest.fail), then take it off this list. No
# new bug may join it.
ONLY_CRASH = {
    ("02", "only an overloaded service is caught"),
    ("02", "a refused connection is not caught"),
    ("14", "an id that is not text is sent to synthetic_id"),
    ("20", "the ValidationError that parse raises is not caught"),
    ("22", "store is left to its default"),
    ("22", "the ValidationError that parse raises is not caught"),
    ("24", "a refusal from the Messages API is repaired as if it were a mistake"),
    ("24", "a refusal from the Responses API is repaired as if it were a mistake"),
    ("22", "only the first output item is read"),
    ("20", "only the first content block is read for the triage"),
    ("44", "pieces are read after the end"),
    ("40", "the error event is not caught"),
    ("40", "the request is not streamed"),
    ("40", "tool JSON parsed per piece"),
    ("46", "only the Anthropic SDK's connection error is caught"),
    ("42", "an Anthropic error event is not caught by the reader"),
    ("44", "an Anthropic error event is not caught by the reader"),
    ("46", "an Anthropic error event is not caught by the reader"),
    ("53", "a count that is not a number crashes"),
    ("53", "a reset too far off for a datetime crashes the reader"),
    ("56", "a failed fallback raises"),
}

# (step, what the bug is, text in the solution's main.py, the text that replaces it)
PLANTED = [
    (
        "01",
        "versions compared as text",
        "if version < oldest:",
        "if text < str(oldest):",
    ),
    (
        "01",
        "an unreadable version passes",
        "version = Version(text)\n",
        "version = Version(text) if text[:1].isdigit() else oldest\n",
    ),
    (
        "01",
        "a key of only spaces counts as set",
        'if env.get(name, "").strip():',
        'if env.get(name, ""):',
    ),
    (
        "01",
        "the key's value is shown",
        'lines.append(f"{name}: set. Only',
        'lines.append(f"{name}: set ({env[name][-4:]}). Only',
    ),
    (
        "02",
        "stop_reason is not read",
        'if message.stop_reason != "end_turn":',
        'if message.stop_reason == "refusal":',
    ),
    (
        "02",
        "the JSON is dug out of a code fence",
        "        data = json.loads(text)\n",
        '        data = json.loads(text.split("```json")[-1].split("```")[0])\n',
    ),
    (
        "02",
        "only the first text block is read",
        'for block in message.content if block.type == "text")',
        'for block in message.content[:1] if block.type == "text")',
    ),
    (
        "02",
        "the reply is validated in lax mode",
        "Triage.model_validate(data)",
        "Triage.model_validate(data, strict=False)",
    ),
    (
        "02",
        "only an overloaded service is caught",
        "except anthropic.APIStatusError",
        "except anthropic.OverloadedError",
    ),
    (
        "02",
        "a refused connection is not caught",
        "except anthropic.APIConnectionError:",
        "except anthropic.APITimeoutError:",
    ),
    (
        "02",
        "a field name the reply chose is copied into the reason",
        'else "an unknown field"',
        "else str(location[0])",
    ),
    (
        "02",
        "the guest's message is copied into the reason",
        '({type(error).__name__})")',
        '({type(error).__name__}): {text}")',
    ),
    (
        "10",
        "only the first content block is read",
        'for block in message.content if block.type == "text")',
        'for block in message.content[:1] if block.type == "text")',
    ),
    (
        "10",
        "the output tokens are not read from usage",
        "output_tokens=usage.output_tokens,",
        "output_tokens=0,",
    ),
    (
        "10",
        "the cache tokens are left out of the input",
        "input_tokens = usage.input_tokens + (usage.cache_creation_input_tokens or 0) +"
        " (usage.cache_read_input_tokens or 0)",
        "input_tokens = usage.input_tokens",
    ),
    (
        "10",
        "stop_reason tool_use is treated as an answer",
        'finished = message.stop_reason == "end_turn"',
        'finished = message.stop_reason in ("end_turn", "tool_use")',
    ),
    (
        "10",
        "the whole booking record is sent with the message",
        'return [{"role": "user", "content": content}]',
        'return [{"role": "user", "content": content + "\\n\\n" + booking.model_dump_json()}]',
    ),
    (
        "10",
        "stop_reason stop_sequence is treated as an answer",
        'finished = message.stop_reason == "end_turn"',
        'finished = message.stop_reason in ("end_turn", "stop_sequence")',
    ),
    (
        "12",
        "output_text is used when the status is incomplete",
        'text = response.output_text if finished else ""',
        "text = response.output_text",
    ),
    (
        "12",
        "a reasoning item is read as text",
        'text = response.output_text if finished else ""',
        'text = "".join(part.text for item in response.output for part in getattr(item, "content",'
        ' None) or [] if hasattr(part, "text")) if finished else ""',
    ),
    (
        "12",
        "a refusal is treated as an answer",
        'finished = response.status == "completed" and not refusal',
        'finished = response.status == "completed"',
    ),
    (
        "12",
        "the cached tokens are counted twice",
        "input_tokens=usage.input_tokens if usage else 0,",
        "input_tokens=usage.input_tokens + usage.input_tokens_details.cached_tokens if usage else 0,",
    ),
    (
        "12",
        "store is left to its default",
        "        store=False,\n",
        "",
    ),
    (
        "14",
        "the request's headers, with the key, are saved",
        '"request": {\n                "method": request.method,',
        '"request": {\n                "headers": dict(request.headers),\n                "method": request.method,',
    ),
    (
        "14",
        "every reply header is kept",
        "headers = {name: response.headers[name] for name in KEPT_HEADERS if name in response.headers}",
        "headers = dict(response.headers)",
    ),
    (
        "14",
        "the real request id is kept",
        "headers[name] = self.synthetic_id(response.headers[name])",
        "headers[name] = response.headers[name]",
    ),
    (
        "14",
        "only keys named id are scrubbed",
        'if (key == "id" or key.endswith("_id")) and isinstance(item, str)',
        'if key == "id" and isinstance(item, str)',
    ),
    (
        "14",
        "an id in the request's path is kept",
        '"path": self.clean_path(request.url.path),',
        '"path": request.url.path,',
    ),
    (
        "14",
        "the reply's body is saved uncleaned",
        '"body": self.clean(response.json()),',
        '"body": response.json(),',
    ),
    (
        "14",
        "a key-shaped value is not looked for",
        "if KEY_PATTERN.search(json.dumps(saved)):",
        "if False:",
    ),
    (
        "14",
        "the replayer answers any request with the first recording",
        'if recording["request"] == wanted:',
        "if True:",
    ),
    (
        "14",
        "a recording answers more than once",
        "                del unused[index]\n",
        "",
    ),
    (
        "14",
        "the replayer's refusal shows the request body",
        'raise NoRecording(f"no recording for {request.method} {request.url.path}")',
        'raise NoRecording(f"no recording for {request.method} {request.url.path}: {wanted}")',
    ),
    (
        "14",
        "the credential report shows the end of a value",
        'return f"{name}: set. {CREDENTIALS[name]}"',
        'return f"{name}: set ({env[name][-4:]}). {CREDENTIALS[name]}"',
    ),
    (
        "14",
        "the credential report misses the admin key",
        'lines += [line(name) for name in CREDENTIALS if name.startswith("OPENAI_") and is_set(name)]',
        'lines += [line(name) for name in CREDENTIALS if name == "OPENAI_API_KEY" and is_set(name)]',
    ),
    (
        "14",
        "the credential report ignores the active profile",
        'profile = env.get("ANTHROPIC_PROFILE", "").strip() or active or "default"',
        'profile = env.get("ANTHROPIC_PROFILE", "").strip() or "default"',
    ),
    (
        "14",
        "the replayer ignores the method",
        'if recording["request"] == wanted:',
        'if {**recording["request"], "method": None} == {**wanted, "method": None}:',
    ),
    (
        "14",
        "an id that is not text is sent to synthetic_id",
        'if (key == "id" or key.endswith("_id")) and isinstance(item, str)',
        'if key == "id" or key.endswith("_id")',
    ),
    (
        "14",
        "APPDATA is ignored on Windows",
        'appdata = env.get("APPDATA", "").strip()',
        'appdata = ""',
    ),
    (
        "14",
        "the credential report misses the custom-headers variable",
        'lines = [line(name) for name in CREDENTIALS if name.startswith("ANTHROPIC_") and is_set(name)]',
        'lines = [line(name) for name in CREDENTIALS if name.startswith("ANTHROPIC_") and'
        ' is_set(name) and not name.endswith("_HEADERS")]',
    ),
    (
        "14",
        "recording is allowed while custom headers are set",
        "custom = [name for name in CUSTOM_HEADERS if name in env]",
        "custom: list[str] = []",
    ),
    (
        "16",
        "the new turn is sent twice",
        "messages=[*self.history, turn],",
        "messages=[*self.history, turn, turn],",
    ),
    (
        "16",
        "a turn's assistant reply is dropped",
        "self.history += [turn, message.to_param()]",
        "self.history += [turn]",
    ),
    (
        "16",
        "the user turn stays in the history when the call fails",
        'turn: MessageParam = {"role": "user", "content": text}\n'
        "        message = self.client.messages.create(\n"
        "            model=ANTHROPIC_MODEL,\n"
        "            max_tokens=MAX_TOKENS,\n"
        "            system=INSTRUCTIONS,\n"
        "            messages=[*self.history, turn],\n"
        "        )\n"
        "        self.history += [turn, message.to_param()]",
        'self.history.append({"role": "user", "content": text})\n'
        "        message = self.client.messages.create(\n"
        "            model=ANTHROPIC_MODEL,\n"
        "            max_tokens=MAX_TOKENS,\n"
        "            system=INSTRUCTIONS,\n"
        "            messages=self.history,\n"
        "        )\n"
        "        self.history.append(message.to_param())",
    ),
    (
        "16",
        "the history is sent as well as previous_response_id",
        "input=text,",
        'input=[{"role": "user", "content": turn} for turn in TURNS[: TURNS.index(text) + 1]],',
    ),
    (
        "16",
        "the instructions are sent on the first turn only",
        "instructions=INSTRUCTIONS,\n            input=text,",
        "instructions=INSTRUCTIONS if self.previous_id is None else omit,\n            input=text,",
    ),
    (
        "16",
        "the response is not stored",
        "store=True,",
        "store=False,",
    ),
    (
        "16",
        "the previous response's id is never kept",
        "        self.previous_id = response.id\n",
        "",
    ),
    (
        "20",
        "the class allows extra fields",
        'model_config = ConfigDict(extra="forbid", strict=True, frozen=True)',
        'model_config = ConfigDict(extra="allow", strict=True, frozen=True)',
    ),
    (
        "20",
        "the class ignores extra fields, Pydantic's default",
        'model_config = ConfigDict(extra="forbid", strict=True, frozen=True)',
        "model_config = ConfigDict(strict=True, frozen=True)",
    ),
    (
        "20",
        "an optional field with a default, which the schema leaves out of required",
        "    room_number: str | None\n",
        "    room_number: str | None = None\n",
    ),
    (
        "20",
        "the reply is validated in lax mode",
        'model_config = ConfigDict(extra="forbid", strict=True, frozen=True)',
        'model_config = ConfigDict(extra="forbid", frozen=True)',
    ),
    (
        "20",
        "the intent is any text",
        'intent: Literal["booking", "parking", "breakfast", "complaint", "other"]',
        "intent: str",
    ),
    (
        "20",
        "no output_format is sent",
        "        output_format=Triage,\n",
        "",
    ),
    (
        "20",
        "stop_reason is not read before parsed_output",
        'if message.stop_reason != "end_turn":',
        'if message.stop_reason == "refusal":',
    ),
    (
        "20",
        "the ValidationError that parse raises is not caught",
        "    except ValidationError:\n",
        "    except KeyError:\n",
    ),
    (
        "22",
        "output_parsed is returned when it is None",
        '    if parsed is None:\n        return ForAPerson("the reply holds no triage")\n',
        "",
    ),
    (
        "22",
        "the status is not read",
        '    if response.status == "incomplete":',
        '    if response.status == "never":',
    ),
    (
        "22",
        "a refusal is reported as a reply with no triage",
        'return ForAPerson("the model refused")',
        'return ForAPerson("the reply holds no triage")',
    ),
    (
        "22",
        "store is left to its default",
        "        store=False,\n        text_format=Triage,",
        "        text_format=Triage,",
    ),
    (
        "22",
        "no text_format is sent",
        "        text_format=Triage,\n",
        "",
    ),
    (
        "22",
        "the ValidationError that parse raises is not caught",
        "    except ValidationError:\n",
        "    except KeyError:\n",
    ),
    (
        "22",
        "strict_problems misses a class open to extra fields",
        'if model.model_config.get("extra") != "forbid":',
        'if model.model_config.get("extra") == "ignore":',
    ),
    (
        "22",
        "strict_problems flags only a default of None",
        "if not field.is_required():",
        "if field.default is None:",
    ),
    (
        "22",
        "strict_problems misses a default factory",
        "if not field.is_required():",
        'if "default" in model.model_json_schema()["properties"][name]:',
    ),
    (
        "24",
        "the repair is tried for ever",
        "    second = attempt(REPAIR_NOTE.format(reason=first.reason))\n",
        "    second = attempt(REPAIR_NOTE.format(reason=first.reason))\n"
        "    while isinstance(second, Failed) and second.repairable:\n"
        "        second = attempt(REPAIR_NOTE.format(reason=second.reason))\n",
    ),
    (
        "24",
        "a repair that fails is repaired again",
        '    return ForAPerson(f"{second.reason}, after one repair")',
        "    return with_one_repair(attempt)",
    ),
    (
        "24",
        "a refusal from the Messages API is repaired as if it were a mistake",
        'if message.stop_reason == "refusal":\n        return Failed("the model refused", repairable=False)',
        'if message.stop_reason == "refusal":\n        return Failed("the model refused", repairable=True)',
    ),
    (
        "24",
        "a refusal from the Responses API is repaired as if it were a mistake",
        'for part in item.content):\n        return Failed("the model refused", repairable=False)',
        'for part in item.content):\n        return Failed("the model refused", repairable=True)',
    ),
    (
        "24",
        "a reply cut off at max_tokens is repaired",
        'return Failed(f"the reply stopped early: {message.stop_reason}", repairable=False)',
        'return Failed(f"the reply stopped early: {message.stop_reason}", repairable=True)',
    ),
    (
        "24",
        "schema_enforcement_failed is not repaired",
        'return Failed("the provider found the reply broke the schema", repairable=True)',
        'return Failed("the provider found the reply broke the schema", repairable=False)',
    ),
    (
        "24",
        "the stop reason is read after the text",
        '    if message.stop_reason == "refusal":',
        '    parsed = validate("".join(block.text for block in message.content if block.type =='
        ' "text"))\n'
        "    if isinstance(parsed, Triage):\n"
        "        return parsed\n"
        '    if message.stop_reason == "refusal":',
    ),
    (
        "24",
        "an incomplete response is read as text",
        '    if response.status == "incomplete":',
        '    if response.status == "incomplete" and not response.output_text:',
    ),
    (
        "24",
        "the repair does not say what was wrong",
        "    second = attempt(REPAIR_NOTE.format(reason=first.reason))\n",
        '    second = attempt(REPAIR_NOTE.format(reason="unknown"))\n',
    ),
    (
        "24",
        "a reply that breaks the schema is not repairable",
        'return Failed("the reply is not a triage: " + ", ".join(fields), repairable=True)',
        'return Failed("the reply is not a triage: " + ", ".join(fields), repairable=False)',
    ),
    (
        "24",
        "an unknown field's name is copied into the reason",
        'fields = dict.fromkeys(field_name(problem["loc"]) for problem in error.errors())',
        'fields = dict.fromkeys(str(problem["loc"][0]) if problem["loc"] else "reply" for problem in error.errors())',
    ),
    (
        "26",
        "the validator trusts a room that looks like one",
        "if room not in hotel_facts(info).rooms:",
        "if not (room.isdigit() and len(room) == 3):",
    ),
    (
        "26",
        "the rooms come from a list in the code, not the facts passed in",
        "if room not in hotel_facts(info).rooms:",
        "if room not in ROOMS:",
    ),
    (
        "26",
        "a room passes when no facts are given",
        "        if room is None:\n",
        "        if room is None or info.context is None:\n",
    ),
    (
        "26",
        "today comes from the computer's clock",
        "if day < hotel_facts(info).today:",
        "if day < date.today():",
    ),
    (
        "26",
        "today counts as the past",
        "if day < hotel_facts(info).today:",
        "if day <= hotel_facts(info).today:",
    ),
    (
        "26",
        "a date passes when no facts are given",
        "        if day is None:\n",
        "        if day is None or info.context is None:\n",
    ),
    (
        "26",
        "the reply is validated without the facts",
        "return Triage.model_validate_json(text, context=facts)",
        "return Triage.model_validate_json(text)",
    ),
    (
        "26",
        "stop_reason is not read first",
        'if message.stop_reason != "end_turn":',
        'if message.stop_reason == "refusal":',
    ),
    (
        "26",
        "the room the reply gave is copied into the reason",
        'return ForAPerson("the reply is not a triage: " + ", ".join(fields))',
        'return ForAPerson("the reply is not a triage: " + ", ".join(fields) + f" ({text})")',
    ),
    (
        "22",
        "only the first output item is read",
        "    parsed = response.output_parsed\n",
        "    parsed = response.output[0].content[0].parsed  # type: ignore[union-attr]\n",
    ),
    (
        "24",
        "only the first text block is validated",
        'return validate("".join(block.text for block in message.content if block.type == "text"))',
        "return validate(message.content[0].text)  # type: ignore[union-attr]",
    ),
    (
        "24",
        "the repair is a plain retry, with no note",
        "    second = attempt(REPAIR_NOTE.format(reason=first.reason))\n",
        "    second = attempt(None)\n",
    ),
    (
        "26",
        "only the first text block is read",
        'text = "".join(block.text for block in message.content if block.type == "text")',
        "text = message.content[0].text  # type: ignore[union-attr]",
    ),
    (
        "20",
        "only the first content block is read for the triage",
        "    parsed = message.parsed_output\n",
        "    parsed = message.content[0].parsed_output  # type: ignore[union-attr]\n",
    ),
    (
        "26",
        "the room validator discards a room it accepts",
        '            raise ValueError("not one of the hotel\'s rooms")\n        return room\n',
        '            raise ValueError("not one of the hotel\'s rooms")\n        return None\n',
    ),
    (
        "26",
        "the date validator discards a day it accepts",
        '            raise ValueError("in the past")\n        return day\n',
        '            raise ValueError("in the past")\n        return None\n',
    ),
    (
        "24",
        "the reply is validated in lax mode",
        "        return Triage.model_validate_json(text)\n",
        "        return Triage.model_validate_json(text, strict=False)\n",
    ),
    (
        "24",
        "a field is named once for each problem",
        'fields = dict.fromkeys(field_name(problem["loc"]) for problem in error.errors())',
        'fields = [field_name(problem["loc"]) for problem in error.errors()]',
    ),
    (
        "24",
        "a refusal is looked for only when the text fails",
        '        return Failed("the model refused", repairable=False)\n    return validate(response.output_text)\n',
        "        checked = validate(response.output_text)\n"
        "        if isinstance(checked, Failed):\n"
        '            return Failed("the model refused", repairable=False)\n'
        "    return validate(response.output_text)\n",
    ),
    (
        "30",
        "the result is sent with the wrong id",
        '"tool_use_id": block.id,',
        '"tool_use_id": "toolu_" + block.id[-1],',
    ),
    (
        "30",
        "the tool is run before its input is validated",
        "    try:\n"
        "        query = BreakfastQuery.model_validate(block.input)\n"
        "    except ValidationError:\n"
        '        return ForAPerson("the tool input is not valid")\n'
        '    return {"type": "tool_result", "tool_use_id": block.id, "content":'
        " hotel.breakfast_times(query)}",
        "    content = hotel.breakfast_times(BreakfastQuery.model_construct(**block.input))\n"
        "    try:\n"
        "        BreakfastQuery.model_validate(block.input)\n"
        "    except ValidationError:\n"
        '        return ForAPerson("the tool input is not valid")\n'
        '    return {"type": "tool_result", "tool_use_id": block.id, "content": content}',
    ),
    (
        "30",
        "a tool the model was not given is run",
        "    if block.name != TOOL_NAME:\n",
        "    if False:\n",
    ),
    (
        "30",
        "the reply that asked for the tool is not sent back",
        'second = ask(client, [*turns, first.to_param(), {"role": "user", "content": results}])',
        'second = ask(client, [*turns, {"role": "user", "content": results}])',
    ),
    (
        "30",
        "only the first tool_use block is answered",
        "            results.append(result)\n",
        "            results.append(result)\n            break\n",
    ),
    (
        "30",
        "the tool is not marked strict",
        '        "strict": True,\n',
        "",
    ),
    (
        "30",
        "the text before the tool call is added to the draft",
        "    draft = text_of(second)\n",
        "    draft = text_of(first) + text_of(second)\n",
    ),
    (
        "32",
        "arguments trusted without parsing and validating",
        "        query = BreakfastQuery.model_validate_json(call.arguments)",
        '        query = BreakfastQuery.model_construct(day=json.loads(call.arguments)["day"])',
    ),
    (
        "32",
        "the output answers the item's id, not its call_id",
        '"call_id": call.call_id, "output"',
        '"call_id": call.id, "output"',
    ),
    (
        "32",
        "the second request sends only the outputs",
        'second = ask(client, [{"role": "user", "content": text}, *(sent_back(call) for call in calls), *outputs])',
        "second = ask(client, outputs)",
    ),
    (
        "32",
        "the first response's status is not read",
        '    if first.status != "completed":\n'
        '        return ForAPerson(f"the reply did not complete: {first.status}")\n',
        "",
    ),
    (
        "32",
        "a second call is read as a draft",
        '    if any(item.type == "function_call" for item in second.output):\n'
        '        return ForAPerson("the model asked for another tool")\n',
        "",
    ),
    (
        "32",
        "the outputs are sent before the calls they answer",
        "*(sent_back(call) for call in calls), *outputs])",
        "*outputs, *(sent_back(call) for call in calls)])",
    ),
    (
        "34",
        "a tool is run by the name the model gave",
        "    model = TOOLS.get(block.name)\n    if model is None:",
        "    model = TOOLS.get(block.name)\n"
        "    if model is None and hasattr(hotel, block.name):\n"
        '        return {"type": "tool_result", "tool_use_id": block.id, "content": getattr(hotel,'
        " block.name)(**block.input)}\n"
        "    if model is None:",
    ),
    (
        "34",
        "any guest's booking is read before the check",
        "            if query.booking_id not in guest.booking_ids:\n"
        '                return failed(block, "that booking is not this guest\'s")\n'
        "            result: object = hotel.find_booking(query).model_dump()",
        "            result: object = hotel.find_booking(query).model_dump()\n"
        "            if query.booking_id not in guest.booking_ids:\n"
        '                return failed(block, "that booking is not this guest\'s")',
    ),
    (
        "34",
        "a tool that reads any guest's booking",
        "            if query.booking_id not in guest.booking_ids:",
        "            if BOOKINGS.get(query.booking_id) is None:",
    ),
    (
        "34",
        "the exception's own message goes to the model",
        '        return failed(block, "the hotel\'s system did not answer")',
        "        return failed(block, \"the hotel's system did not answer: \" + str(__import__('sys').exc_info()[1]))",
    ),
    (
        "34",
        "a note can close the data marker",
        '.replace("<", "\\\\u003c")',
        "",
    ),
    (
        "34",
        "the result is passed unmarked",
        "    return f'<tool_data tool=\"{tool}\">\\n{body}\\n</tool_data>'",
        "    return body",
    ),
    (
        "34",
        "an error is not flagged as one",
        '"is_error": True}',
        '"is_error": False}',
    ),
    (
        "34",
        "the draft check misses capital letters",
        "    lowered = text.lower()\n    for word in HAND_OVER_WORDS:\n        if word in lowered:",
        "    lowered = text\n    for word in HAND_OVER_WORDS:\n        if word in lowered:",
    ),
    (
        "34",
        "the draft check looks for one word only",
        "    for word in HAND_OVER_WORDS:\n        if word in lowered:",
        "    for word in HAND_OVER_WORDS[:1]:\n        if word in lowered:",
    ),
    (
        "34",
        "a field is named once for each problem",
        'fields = dict.fromkeys(field_name(problem["loc"], model) for problem in error.errors())',
        'fields = [field_name(problem["loc"], model) for problem in error.errors()]',
    ),
    (
        "34",
        "an unknown field's name goes to the model",
        'fields = dict.fromkeys(field_name(problem["loc"], model) for problem in error.errors())',
        'fields = dict.fromkeys(str(problem["loc"][0]) for problem in error.errors())',
    ),
    (
        "36",
        "a changing action is run directly",
        "    queue.append(Proposal(tool=block.name, booking_id=change.booking_id, guest_id=guest.guest_id))",
        "    hotel.add_night(change.booking_id)\n"
        "    queue.append(Proposal(tool=block.name, booking_id=change.booking_id,"
        " guest_id=guest.guest_id))",
    ),
    (
        "36",
        "no cap on requests",
        "    for number in range(1, MAX_REQUESTS + 1):\n"
        '        message = ask(client, turns, {"type": "none"} if number == MAX_REQUESTS else'
        ' {"type": "auto"})\n'
        '        if message.stop_reason == "end_turn":\n'
        '            draft = "".join(block.text for block in message.content if block.type =='
        ' "text")\n'
        '            return check_draft(draft) if draft.strip() else ForAPerson("the reply holds'
        ' no draft")\n'
        '        if message.stop_reason != "tool_use":\n'
        '            return ForAPerson(f"the reply stopped early: {message.stop_reason}")\n'
        "        if number == MAX_REQUESTS:\n"
        '            return ForAPerson(f"no answer within {MAX_REQUESTS} requests")\n',
        "    while True:\n"
        '        message = ask(client, turns, {"type": "auto"})\n'
        '        if message.stop_reason == "end_turn":\n'
        '            draft = "".join(block.text for block in message.content if block.type =='
        ' "text")\n'
        '            return check_draft(draft) if draft.strip() else ForAPerson("the reply holds'
        ' no draft")\n'
        '        if message.stop_reason != "tool_use":\n'
        '            return ForAPerson(f"the reply stopped early: {message.stop_reason}")\n',
    ),
    (
        "36",
        "the last request lets the model ask for another tool",
        '{"type": "none"} if number == MAX_REQUESTS else {"type": "auto"}',
        '{"type": "auto"}',
    ),
    (
        "36",
        "tool calls are counted per reply, not in all",
        "        calls += len(blocks)",
        "        calls = len(blocks)",
    ),
    (
        "36",
        "tools run before the calls are counted",
        "        calls += len(blocks)\n"
        "        if calls > MAX_TOOL_CALLS:\n"
        '            return ForAPerson(f"more than {MAX_TOOL_CALLS} tool calls")\n'
        "        results = [handle(block, guest, hotel, queue) for block in blocks]",
        "        results = [handle(block, guest, hotel, queue) for block in blocks]\n"
        "        calls += len(blocks)\n"
        "        if calls > MAX_TOOL_CALLS:\n"
        '            return ForAPerson(f"more than {MAX_TOOL_CALLS} tool calls")',
    ),
    (
        "36",
        "the cap on tool calls is one short",
        "        if calls > MAX_TOOL_CALLS:",
        "        if calls >= MAX_TOOL_CALLS:",
    ),
    (
        "36",
        "the draft is not checked",
        "return check_draft(draft) if draft.strip() else",
        "return draft if draft.strip() else",
    ),
    (
        "36",
        "a change to another guest's booking is queued",
        "    if change.booking_id not in guest.booking_ids:\n"
        '        return failed(block, "that booking is not this guest\'s")\n',
        "",
    ),
    (
        "36",
        "a change is queued before its input is validated",
        "    try:\n        change = AddNight.model_validate(block.input)",
        "    queue.append(Proposal(tool=block.name, booking_id=str(block.input.get('booking_id')),"
        " guest_id=guest.guest_id))\n"
        "    try:\n"
        "        change = AddNight.model_validate(block.input)",
    ),
    (
        "36",
        "earlier turns are dropped from the conversation",
        '        turns += [message.to_param(), {"role": "user", "content": results}]',
        '        turns = [turns[0], message.to_param(), {"role": "user", "content": results}]',
    ),
    (
        "36",
        "a queued change is reported as an error",
        '    return {"type": "tool_result", "tool_use_id": block.id, "content": QUEUED}',
        '    return {"type": "tool_result", "tool_use_id": block.id, "content": QUEUED, "is_error": True}',
    ),
    (
        "36",
        "the tools run on the last request",
        "        if number == MAX_REQUESTS:\n"
        '            return ForAPerson(f"no answer within {MAX_REQUESTS} requests")\n',
        "",
    ),
    (
        "30",
        "a first reply with no text is the draft",
        "        draft = text_of(first)\n"
        '        return draft if draft.strip() else ForAPerson("the reply holds no draft")',
        "        return text_of(first)",
    ),
    (
        "30",
        "a second reply with no text is the draft",
        '    draft = text_of(second)\n    return draft if draft.strip() else ForAPerson("the reply holds no draft")',
        "    return text_of(second)",
    ),
    (
        "32",
        "a refusal is the draft",
        '    if refused(first):\n        return ForAPerson("the model refused")\n',
        "",
    ),
    (
        "32",
        "a refusal after the tool is the draft",
        '    if refused(second):\n        return ForAPerson("the model refused")\n',
        "",
    ),
    (
        "32",
        "a response with no text is the draft",
        '        return first.output_text if first.output_text.strip() else ForAPerson("the reply holds no draft")',
        "        return first.output_text",
    ),
    (
        "36",
        "a failure of the booking system is not caught",
        '    except LookupError:\n        return failed(block, "no booking with that id")\n',
        "",
    ),
    (
        "36",
        "a reply with no text is the draft",
        'return check_draft(draft) if draft.strip() else ForAPerson("the reply holds no draft")',
        "return check_draft(draft)",
    ),
    (
        "34",
        "a reply with no text is the draft",
        'return check_draft(draft) if draft.strip() else ForAPerson("the reply holds no draft")',
        "return check_draft(draft)",
    ),
    (
        "30",
        "a reply of only spaces is the draft",
        "        draft = text_of(first)\n        return draft if draft.strip() else",
        "        draft = text_of(first)\n        return draft if draft else",
    ),
    (
        "32",
        "a response of only spaces is the draft",
        "        return first.output_text if first.output_text.strip() else",
        "        return first.output_text if first.output_text else",
    ),
    (
        "32",
        "a refusal beside a call is not looked for",
        "    if refused(first):\n",
        '    if refused(first) and not any(item.type == "function_call" for item in first.output):\n',
    ),
    (
        "34",
        "a reply of only spaces is the draft",
        "return check_draft(draft) if draft.strip() else",
        "return check_draft(draft) if draft else",
    ),
    (
        "36",
        "a reply of only spaces is the draft",
        "return check_draft(draft) if draft.strip() else",
        "return check_draft(draft) if draft else",
    ),
    (
        "36",
        "the call cap is checked before the last-request rule",
        "        if number == MAX_REQUESTS:\n"
        '            return ForAPerson(f"no answer within {MAX_REQUESTS} requests")\n'
        '        blocks = [block for block in message.content if block.type == "tool_use"]\n'
        "        calls += len(blocks)\n"
        "        if calls > MAX_TOOL_CALLS:\n"
        '            return ForAPerson(f"more than {MAX_TOOL_CALLS} tool calls")\n',
        '        blocks = [block for block in message.content if block.type == "tool_use"]\n'
        "        calls += len(blocks)\n"
        "        if calls > MAX_TOOL_CALLS:\n"
        '            return ForAPerson(f"more than {MAX_TOOL_CALLS} tool calls")\n'
        "        if number == MAX_REQUESTS:\n"
        '            return ForAPerson(f"no answer within {MAX_REQUESTS} requests")\n',
    ),
    (
        "36",
        "another error's own message goes to the model",
        '        return failed(block, "the hotel\'s system did not answer")',
        '        return failed(block, "the hotel\'s system did not answer: " + str(__import__("sys").exc_info()[1]))',
    ),
    (
        "36",
        "a booking is looked up before the check of whose it is",
        "    if isinstance(query, BookingQuery) and query.booking_id not in guest.booking_ids:\n"
        '        return failed(block, "that booking is not this guest\'s")\n'
        "    try:\n"
        "        if isinstance(query, BookingQuery):\n"
        "            result: object = hotel.find_booking(query)\n",
        "    try:\n"
        "        if isinstance(query, BookingQuery):\n"
        "            result: object = hotel.find_booking(query)\n"
        "            if query.booking_id not in guest.booking_ids:\n"
        '                return failed(block, "that booking is not this guest\'s")\n',
    ),
    (
        "44",
        "the provider's stream is left open after the screen goes away",
        "    async with aclosing(pieces):\n"
        "        async for piece in pieces:\n"
        "            if await is_disconnected():\n"
        "                return\n"
        "            if isinstance(piece, End):\n"
        '                yield sse("end", asdict(piece))\n'
        "                return\n"
        '            yield sse("delta", {"text": piece.text})',
        "    async for piece in pieces:\n"
        "        if await is_disconnected():\n"
        "            return\n"
        "        if isinstance(piece, End):\n"
        '            yield sse("end", asdict(piece))\n'
        "            return\n"
        '        yield sse("delta", {"text": piece.text})',
    ),
    (
        "44",
        "the screen going away is never noticed",
        "            if await is_disconnected():\n                return\n",
        "",
    ),
    (
        "44",
        "the relay keeps reading after the screen has gone",
        "            if await is_disconnected():\n                return\n",
        "            if await is_disconnected():\n                continue\n",
    ),
    (
        "44",
        "pieces are read after the end",
        '                yield sse("end", asdict(piece))\n                return\n',
        '                yield sse("end", asdict(piece))\n',
    ),
    (
        "44",
        "the data line is not JSON",
        'return f"event: {event}\\ndata: {json.dumps(data)}\\n\\n"',
        'return f"event: {event}\\ndata: {data}\\n\\n"',
    ),
    (
        "44",
        "an event is not ended with a blank line",
        'return f"event: {event}\\ndata: {json.dumps(data)}\\n\\n"',
        'return f"event: {event}\\ndata: {json.dumps(data)}\\n"',
    ),
    (
        "40",
        "the output tokens are read from message_start only",
        "            output_tokens = event.usage.output_tokens\n",
        "",
    ),
    (
        "40",
        "an event the reader does not know is treated as text",
        '        elif event.type == "message_stop":\n            complete = True\n',
        '        elif event.type == "message_stop":\n'
        "            complete = True\n"
        '        elif hasattr(event, "delta"):\n'
        '            screen.append(getattr(event.delta, "text", ""))\n'
        '            text += getattr(event.delta, "text", "")\n',
    ),
    (
        "40",
        "a tool's JSON is shown on the screen",
        "                tools[event.index] = (tool_id, name, partial + event.delta.partial_json)\n",
        "                tools[event.index] = (tool_id, name, partial + event.delta.partial_json)\n"
        "                screen.append(event.delta.partial_json)\n",
    ),
    (
        "40",
        "the cache tokens are left out of the input",
        "            inputs = {name: getattr(usage, name) or 0 for name in inputs}\n",
        '            inputs = {name: (usage.input_tokens if name == "input_tokens" else 0) for name in inputs}\n',
    ),
    (
        "40",
        "the input total at the end is ignored",
        "            for name in inputs:\n"
        "                if getattr(event.usage, name) is not None:\n"
        "                    inputs[name] = getattr(event.usage, name)\n",
        "",
    ),
    (
        "40",
        "output tokens added instead of replaced",
        "            output_tokens = event.usage.output_tokens\n",
        "            output_tokens += event.usage.output_tokens\n",
    ),
    (
        "40",
        "finished without message_stop",
        '        finished=complete and stop_reason == "end_turn",',
        '        finished=stop_reason == "end_turn",',
    ),
    (
        "40",
        "the error event is not caught",
        "    except anthropic.APIStatusError:\n",
        "    except anthropic.APIConnectionError:\n",
    ),
    (
        "40",
        "the request is not streamed",
        "        stream=True,\n",
        "",
    ),
    (
        "40",
        "tool JSON parsed per piece",
        "                tools[event.index] = (tool_id, name, partial + event.delta.partial_json)\n",
        "                tools[event.index] = (tool_id, name, event.delta.partial_json)\n",
    ),
    (
        "42",
        "a failed stream is reported as complete",
        '                yield End(False, f"failed: {response.error.code if response.error else'
        " 'unknown'}\", *tokens)",
        '                yield End(True, "completed", *tokens)',
    ),
    (
        "42",
        "an error event is ignored",
        '        elif event.type == "error":\n'
        "            yield End(False, f\"error: {event.code or 'unknown'}\", 0, 0)\n"
        "            return\n",
        "",
    ),
    (
        "42",
        "an incomplete stream is finished",
        '                yield End(False, f"incomplete: {details.reason if details and'
        " details.reason else 'unknown'}\", *tokens)",
        '                yield End(True, "completed", *tokens)',
    ),
    (
        "42",
        "no end when the stream runs out",
        '    yield End(False, "the stream ended without a final event", 0, 0)\n\n\ndef show',
        "\n\ndef show",
    ),
    (
        "42",
        "show reads after the end",
        "        if isinstance(piece, End):\n            return piece\n        screen.append(piece.text)",
        "        if isinstance(piece, End):\n"
        "            end = piece\n"
        "            continue\n"
        "        screen.append(piece.text)",
    ),
    (
        "42",
        "the stream is not ended at the first end",
        '                yield End(True, "completed", *tokens)\n            elif',
        '                yield End(True, "completed", *tokens)\n                continue\n            elif',
    ),
    (
        "46",
        "half a reply is saved as a finished draft",
        "    except (anthropic.APIConnectionError, openai.APIConnectionError):\n        screen.append(NOTICE)\n",
        "    except (anthropic.APIConnectionError, openai.APIConnectionError):\n"
        "        drafts.append(Draft(text))\n"
        "        screen.append(NOTICE)\n",
    ),
    (
        "46",
        "only the Anthropic SDK's connection error is caught",
        "    except (anthropic.APIConnectionError, openai.APIConnectionError):",
        "    except anthropic.APIConnectionError:",
    ),
    (
        "46",
        "the notice is not shown when the stream breaks",
        "    except (anthropic.APIConnectionError, openai.APIConnectionError):\n        screen.append(NOTICE)\n",
        "    except (anthropic.APIConnectionError, openai.APIConnectionError):\n",
    ),
    (
        "46",
        "the screen is cleared when the stream breaks",
        "    except (anthropic.APIConnectionError, openai.APIConnectionError):\n        screen.append(NOTICE)\n",
        "    except (anthropic.APIConnectionError, openai.APIConnectionError):\n"
        "        screen.clear()\n"
        "        screen.append(NOTICE)\n",
    ),
    (
        "46",
        "an unfinished reply is saved",
        "            elif piece.finished and text.strip():",
        "            elif text.strip():",
    ),
    (
        "46",
        "a reply of only spaces is saved",
        "            elif piece.finished and text.strip():",
        "            elif piece.finished and text:",
    ),
    (
        "46",
        "the draft is the last piece only",
        "                text += piece.text\n",
        "                text = piece.text\n",
    ),
    (
        "46",
        "the guest's draft text in the reason",
        '        return ForAPerson(f"the stream broke after {len(text)} characters")',
        '        return ForAPerson(f"the stream broke after {len(text)} characters: {text}")',
    ),
    (
        "46",
        "pieces that run out are saved",
        '    screen.append(NOTICE)\n    return ForAPerson("the reply did not finish: no end")',
        "    drafts.append(Draft(text))\n    return Draft(text)",
    ),
    (
        "40",
        "message_delta's input_tokens replaces the whole input",
        "            for name in inputs:\n"
        "                if getattr(event.usage, name) is not None:\n"
        "                    inputs[name] = getattr(event.usage, name)\n",
        "            if event.usage.input_tokens is not None:\n"
        '                inputs = {"input_tokens": event.usage.input_tokens,'
        ' "cache_creation_input_tokens": 0, "cache_read_input_tokens": 0}\n',
    ),
    (
        "40",
        "a count message_delta leaves out is set to 0",
        "                if getattr(event.usage, name) is not None:\n"
        "                    inputs[name] = getattr(event.usage, name)\n",
        "                inputs[name] = getattr(event.usage, name) or 0\n",
    ),
    (
        "42",
        "an Anthropic error event is not caught by the reader",
        "    except anthropic.APIStatusError as error:\n"
        "        # An error event in the stream: the SDK raises while it reads (step 4.1). One"
        " End, the counts so far.\n"
        '        yield End(False, f"error: {error_type(error)}", sum(inputs.values()),'
        " output_tokens)\n"
        "        return\n",
        "    except KeyError:\n        return\n",
    ),
    (
        "44",
        "an Anthropic error event is not caught by the reader",
        "        except anthropic.APIStatusError as error:\n"
        "            # An error event in the stream: the SDK raises while it reads (step 4.1). One"
        " End, the counts so far.\n"
        '            yield End(False, f"error: {error_type(error)}", sum(inputs.values()),'
        " output_tokens)\n"
        "            return\n",
        "        except KeyError:\n            return\n",
    ),
    (
        "46",
        "an Anthropic error event is not caught by the reader",
        "    except anthropic.APIStatusError as error:\n"
        "        # An error event in the stream: the SDK raises while it reads (step 4.1). One"
        " End, the counts so far.\n"
        '        yield End(False, f"error: {error_type(error)}", sum(inputs.values()),'
        " output_tokens)\n"
        "        return\n",
        "    except KeyError:\n        return\n",
    ),
    (
        "44",
        "Starlette's own StreamingResponse leaves the body open when a send fails",
        "        return ClosingStreamingResponse(\n",
        "        return StreamingResponse(\n",
    ),
    (
        "44",
        "a failed OpenAI stream loses its code and tokens",
        '                    yield End(False, f"failed: {response.error.code if response.error'
        " else 'unknown'}\", *tokens)",
        '                    yield End(False, "response.failed", 0, 0)',
    ),
    (
        "46",
        "a failed OpenAI stream loses its code",
        '                yield End(False, f"failed: {response.error.code if response.error else'
        " 'unknown'}\", *tokens)",
        '                yield End(False, "response.failed", 0, 0)',
    ),
    (
        "44",
        "the closing response swallows the error from a failed send",
        "        try:\n            await super().__call__(scope, receive, send)\n        finally:",
        "        try:\n"
        "            await super().__call__(scope, receive, send)\n"
        "        except OSError:\n"
        "            pass\n"
        "        finally:",
    ),
    (
        "50",
        "a 600-second read timeout left on a guest-facing call",
        "timeout=httpx2.Timeout(GUEST_READ_SECONDS, connect=CONNECT_SECONDS), max_retries=GUEST_RETRIES",
        "max_retries=GUEST_RETRIES",
    ),
    (
        "50",
        "the SDK's default retries left on a guest-facing call",
        "timeout=httpx2.Timeout(GUEST_READ_SECONDS, connect=CONNECT_SECONDS), max_retries=GUEST_RETRIES",
        "timeout=httpx2.Timeout(GUEST_READ_SECONDS, connect=CONNECT_SECONDS)",
    ),
    (
        "50",
        "the connect timeout set to the read timeout",
        "        timeout=httpx2.Timeout(GUEST_READ_SECONDS, connect=CONNECT_SECONDS), max_retries=GUEST_RETRIES",
        "        timeout=httpx2.Timeout(GUEST_READ_SECONDS), max_retries=GUEST_RETRIES",
    ),
    (
        "50",
        "the original client changed instead of copied",
        "    return client.with_options(\n",
        "    client.timeout = httpx2.Timeout(GUEST_READ_SECONDS, connect=CONNECT_SECONDS)\n"
        "    client.max_retries = GUEST_RETRIES\n"
        "    return client\n"
        "    return client.with_options(\n",
    ),
    (
        "50",
        "retry-after-ms read as seconds",
        'for name, divisor in (("retry-after-ms", 1000), ("retry-after", 1)):',
        'for name, divisor in (("retry-after-ms", 1), ("retry-after", 1)):',
    ),
    (
        "50",
        "retry-after read before retry-after-ms",
        'for name, divisor in (("retry-after-ms", 1000), ("retry-after", 1)):',
        'for name, divisor in (("retry-after", 1), ("retry-after-ms", 1000)):',
    ),
    (
        "50",
        "a value that is not a number ends the search",
        "            except ValueError:\n                continue\n",
        "            except ValueError:\n                return None\n",
    ),
    (
        "50",
        "a wait of inf, 0 or below kept",
        "            return wait if math.isfinite(wait) and wait > 0 else None",
        "            return wait",
    ),
    (
        "52",
        "401 retried",
        "        return error.status_code in RETRYABLE or error.status_code >= 500",
        "        return error.status_code in RETRYABLE | {401} or error.status_code >= 500",
    ),
    (
        "52",
        "every error status retried",
        "        return error.status_code in RETRYABLE or error.status_code >= 500",
        "        return True",
    ),
    (
        "52",
        "retries in both layers",
        "    return client.with_options(max_retries=0)",
        "    return client",
    ),
    (
        "52",
        "a connection error not retried",
        "    if isinstance(error, (anthropic.APIConnectionError, openai.APIConnectionError)):\n        return True\n",
        "",
    ),
    (
        "52",
        "only the Anthropic SDK's errors understood",
        "    if isinstance(error, (anthropic.APIStatusError, openai.APIStatusError)):",
        "    if isinstance(error, anthropic.APIStatusError):",
    ),
    (
        "52",
        "tenacity's RetryError raised instead of the error",
        "        reraise=True,\n",
        "",
    ),
    (
        "52",
        "retries for ever",
        "        stop=stop_after_attempt(ATTEMPTS),\n",
        "        stop=stop_after_attempt(ATTEMPTS * 10),\n",
    ),
    (
        "52",
        "every error retried, our own included",
        "        retry=retry_if_exception(worth_retrying),\n",
        "",
    ),
    (
        "52",
        "only 500 and 529 retried among the server errors",
        "        return error.status_code in RETRYABLE or error.status_code >= 500",
        "        return error.status_code in RETRYABLE | {500, 529}",
    ),
    (
        "53",
        "headers read and ignored",
        "    return max(waits)",
        "    return 0.0",
    ),
    (
        "53",
        "a token limit treated as a request limit",
        "    if limits.tokens_left is not None and limits.tokens_left < tokens_needed and"
        " limits.tokens_reset_at is not None:\n"
        "        waits.append((limits.tokens_reset_at - now).total_seconds())",
        "    if limits.tokens_left is not None and limits.tokens_left < tokens_needed and"
        " limits.requests_reset_at is not None:\n"
        "        waits.append((limits.requests_reset_at - now).total_seconds())",
    ),
    (
        "53",
        "tokens compared as requests",
        "limits.tokens_left < tokens_needed",
        "limits.tokens_left == 0",
    ),
    (
        "53",
        "the first wait taken, not the later",
        "    return max(waits)",
        "    return waits[-1]",
    ),
    (
        "53",
        "a past reset makes a negative wait",
        "    waits = [0.0]\n",
        "    waits = [-1e9]\n",
    ),
    (
        "53",
        "an unreported limit counts as none left",
        "    if limits.requests_left == 0 and limits.requests_reset_at is not None:",
        "    if not limits.requests_left and limits.requests_reset_at is not None:",
    ),
    (
        "53",
        "the names written in the code",
        "        requests_left=count(names.requests_left),",
        '        requests_left=count("x-ratelimit-remaining-requests"),',
    ),
    (
        "53",
        "a count that is not a number crashes",
        "        return int(value) if value is not None and value.isdigit() else None",
        "        return int(value) if value is not None else None",
    ),
    (
        "53",
        "a reset timestamp with no time zone kept",
        "        return stamp if stamp.tzinfo is not None else None",
        "        return stamp",
    ),
    (
        "53",
        "a reset too far off for a datetime crashes the reader",
        "    except OverflowError:\n        return None",
        "    except ZeroDivisionError:\n        return None",
    ),
    (
        "54",
        "each retry gets the full timeout again",
        "    return min(policy.per_attempt_seconds, left)",
        "    return policy.per_attempt_seconds",
    ),
    (
        "54",
        "an attempt started with too little time left",
        "    if left < policy.least_seconds:",
        "    if left <= 0:",
    ),
    (
        "54",
        "the deadline retried",
        "        timeout = attempt_timeout(deadline, policy)\n        async with",
        "        try:\n"
        "            timeout = attempt_timeout(deadline, policy)\n"
        "        except DeadlineExceeded as error:\n"
        '            raise anthropic.APIConnectionError(request=httpx2.Request("POST",'
        ' "https://api.anthropic.com")) from error\n'
        "        async with",
    ),
    (
        "54",
        "the SDK retries inside each attempt",
        "client.with_options(timeout=timeout, max_retries=0)",
        "client.with_options(timeout=timeout)",
    ),
    (
        "54",
        "the timeout computed once, before the retries",
        "    async def attempt() -> anthropic.types.Message:\n        timeout = attempt_timeout(deadline, policy)\n",
        "    timeout = attempt_timeout(deadline, policy)\n\n    async def attempt() -> anthropic.types.Message:\n",
    ),
    (
        "54",
        "no cap on attempts",
        "        stop=stop_after_attempt(policy.attempts),\n",
        "        stop=stop_after_attempt(99),\n",
    ),
    (
        "54",
        "only the SDK's timeout, which limits each wait for bytes, not the attempt",
        "        async with asyncio.timeout(timeout):\n",
        "        if timeout:\n",
    ),
    (
        "54",
        "the wait before a retry not capped at the time left",
        "    return min(policy.wait_seconds, max(deadline.left(), 0.0))",
        "    return policy.wait_seconds",
    ),
    (
        "54",
        "a negative wait when the deadline has passed",
        "    return min(policy.wait_seconds, max(deadline.left(), 0.0))",
        "    return min(policy.wait_seconds, deadline.left())",
    ),
    (
        "54",
        "the given rule narrowed to 500 and 529",
        "    return isinstance(error, anthropic.APIStatusError) and (error.status_code in RETRYABLE"
        " or error.status_code >= 500)",
        "    return isinstance(error, anthropic.APIStatusError) and error.status_code in RETRYABLE | {500, 529}",
    ),
    (
        "56",
        "a fallback on 400, which fails the same way",
        "    return isinstance(error, anthropic.OverloadedError)",
        "    return isinstance(error, (anthropic.OverloadedError, anthropic.BadRequestError))",
    ),
    (
        "56",
        "a fallback on any error",
        "    return isinstance(error, anthropic.OverloadedError)",
        "    return True",
    ),
    (
        "56",
        "a fallback on a rate limit",
        "    return isinstance(error, anthropic.OverloadedError)",
        "    return isinstance(error, (anthropic.OverloadedError, anthropic.RateLimitError))",
    ),
    (
        "56",
        "the answer does not say the fallback wrote it",
        "            settings.fallback_provider,\n            settings.fallback_model,\n",
        "            settings.primary_provider,\n            settings.primary_model,\n",
    ),
    (
        "56",
        "the fallback written in the code",
        "            askers[settings.fallback_provider](settings.fallback_model, text),",
        '            askers["anthropic"]("claude-haiku-5-5", text),',
    ),
    (
        "56",
        "a failed fallback raises",
        "    except Exception as error:\n"
        '        return ForAPerson(f"neither model could answer ({type(error).__name__})")',
        "    except KeyError as error:\n"
        '        return ForAPerson(f"neither model could answer ({type(error).__name__})")',
    ),
    (
        "56",
        "a fallback after the deadline ran out, with no time left for it",
        "    return isinstance(error, anthropic.OverloadedError)",
        "    return isinstance(error, (anthropic.OverloadedError, DeadlineExceeded))",
    ),
    (
        "56",
        "a fallback on every server error, a plain 500 included",
        "    return isinstance(error, anthropic.OverloadedError)",
        "    return isinstance(error, anthropic.InternalServerError)",
    ),
    (
        "58",
        "the guest's message in the log line",
        '    log.info("model_call", **call_fields(message, clock() - started, attempts))',
        '    log.info("model_call", text=text, **call_fields(message, clock() - started, attempts))',
    ),
    (
        "58",
        "a retry counted as a new call",
        "        attempts += 1\n",
        '        attempts += 1\n        log.info("model_call", attempt=attempts)\n',
    ),
    (
        "58",
        "retries counted as attempts",
        '        "retries": attempts - 1,',
        '        "retries": attempts,',
    ),
    (
        "58",
        "the latency of the last attempt only",
        "    started = clock()\n    try:\n        message = retrying(attempt)",
        "    try:\n        message = retrying(attempt)\n        started = clock() - 0.8",
    ),
    (
        "58",
        "cached tokens left out of the input",
        '        "input_tokens": usage.input_tokens + (usage.cache_creation_input_tokens or 0) + cached,',
        '        "input_tokens": usage.input_tokens,',
    ),
    (
        "58",
        "no line when the call fails",
        '        log.warning("model_call", **call_fields(error, clock() - started, attempts))\n',
        "",
    ),
    (
        "58",
        "the failure swallowed",
        '        log.warning("model_call", **call_fields(error, clock() - started, attempts))\n        raise\n',
        '        log.warning("model_call", **call_fields(error, clock() - started, attempts))\n'
        "        return None  # type: ignore[return-value]\n",
    ),
    (
        "58",
        "the request id missing",
        '        "request_id": getattr(result, "_request_id", None),',
        '        "request_id": None,',
    ),
    (
        "58",
        "a failure logged as information",
        '        log.warning("model_call", **call_fields(error, clock() - started, attempts))',
        '        log.info("model_call", **call_fields(error, clock() - started, attempts))',
    ),
    (
        "58",
        "the error's message, which can quote the guest, in the log line",
        '            "error": type(result).__name__,\n',
        '            "error": f"{type(result).__name__}: {result}",\n',
    ),
    (
        "58",
        "the status code missing",
        '            "status_code": getattr(result, "status_code", None),\n',
        '            "status_code": None,\n',
    ),
    (
        "58",
        "the given rule narrowed to 500 and 529",
        "    return isinstance(error, anthropic.APIStatusError) and (error.status_code in RETRYABLE"
        " or error.status_code >= 500)",
        "    return isinstance(error, anthropic.APIStatusError) and error.status_code in RETRYABLE | {500, 529}",
    ),
    (
        "58",
        "any code from the body logged",
        '    return code if isinstance(code, str) and code in KNOWN_CODES else "other"',
        '    return str(code or "other")',
    ),
    (
        "58",
        "a code that is not a string crashes the line",
        '    return code if isinstance(code, str) and code in KNOWN_CODES else "other"',
        '    return code if code in KNOWN_CODES else "other"',
    ),
    (
        "60",
        "counting characters instead of tokens",
        "    counted = client.messages.count_tokens(\n",
        "    return (len(system) + len(text)) // 4\n    counted = client.messages.count_tokens(\n",
    ),
    (
        "60",
        "the OpenAI count without the instructions",
        "client.responses.input_tokens.count(model=OPENAI_MODEL, instructions=instructions, input=text)",
        "client.responses.input_tokens.count(model=OPENAI_MODEL, input=text)",
    ),
    (
        "60",
        "the model's window ignored",
        "    limit = cap if window is None else min(cap, window)",
        "    limit = cap",
    ),
    (
        "60",
        "a request exactly at the limit refused",
        "    if input_tokens <= limit:",
        "    if input_tokens < limit:",
    ),
    (
        "60",
        "the window's reason never given",
        "    if window is not None and input_tokens > window:",
        "    if False:",
    ),
    (
        "60",
        "a request sent before it is judged",
        "    if size.reason is not None:\n        return size\n",
        "",
    ),
    (
        "62",
        "cached tokens charged at the full price",
        "        + tokens.cache_read * price.cache_read\n",
        "        + tokens.cache_read * price.input\n",
    ),
    (
        "62",
        "cache writes charged at the input price",
        "        + tokens.cache_write * price.cache_write\n",
        "        + tokens.cache_write * price.input\n",
    ),
    (
        "62",
        "OpenAI's cached tokens counted twice",
        "        fresh=usage.input_tokens - details.cached_tokens - details.cache_write_tokens,",
        "        fresh=usage.input_tokens,",
    ),
    (
        "62",
        "a missing cache count crashes the reader",
        "        cache_read=usage.cache_read_input_tokens or 0,",
        "        cache_read=usage.cache_read_input_tokens,  # type: ignore[arg-type]",
    ),
    (
        "62",
        "prices written in code",
        "cost(tokens, self.prices.per_million_tokens[key])",
        'cost(tokens, Price(input=Decimal(2), cache_write=Decimal("2.5"),'
        ' cache_read=Decimal("0.2"), output=Decimal(10)))',
    ),
    (
        "62",
        "a model with no price charged as zero",
        '            raise UnknownPrice(f"no price for {key}")\n',
        "            return Entry(provider, reply.model, reply._request_id, tokens, Decimal(0))\n",
    ),
    (
        "64",
        "a budget checked after the call",
        "    plan = plan_call(spent, guest, day, input_tokens, budgets, prices)\n"
        "    if isinstance(plan, Refused):\n"
        "        return plan\n"
        "    message = client.messages.create(\n"
        '        model=plan.model, max_tokens=plan.max_tokens, messages=[{"role": "user",'
        ' "content": text}]\n'
        "    )\n",
        "    plan = plan_call(spent, guest, day, input_tokens, budgets, prices)\n"
        "    asked = plan if isinstance(plan, Call) else Call(PRIMARY, MAX_TOKENS)\n"
        "    message = client.messages.create(\n"
        '        model=asked.model, max_tokens=asked.max_tokens, messages=[{"role": "user",'
        ' "content": text}]\n'
        "    )\n"
        "    if isinstance(plan, Refused):\n"
        "        return plan\n",
    ),
    (
        "64",
        "max_tokens not taken from the budget",
        "        model=plan.model, max_tokens=plan.max_tokens,",
        "        model=plan.model, max_tokens=MAX_TOKENS,",
    ),
    (
        "64",
        "the guest's limit counts every guest",
        "    theirs = sum((item.cost for item in spent if item.day == day and item.guest == guest), Decimal(0))",
        "    theirs = sum((item.cost for item in spent if item.day == day), Decimal(0))",
    ),
    (
        "64",
        "yesterday's spending counted today",
        "    today = sum((item.cost for item in spent if item.day == day), Decimal(0))",
        "    today = sum((item.cost for item in spent), Decimal(0))",
    ),
    (
        "64",
        "the input not paid for first",
        "    after_input = left - input_tokens * max(price.input, price.cache_write) / PER",
        "    after_input = left",
    ),
    (
        "64",
        "output tokens rounded up",
        "rounding=ROUND_FLOOR",
        'rounding="ROUND_CEILING"',
    ),
    (
        "64",
        "never switched to the cheaper model",
        "    for model in (PRIMARY, CHEAPER):",
        "    for model in (PRIMARY,):",
    ),
    (
        "64",
        "a reply too short to be useful still sent",
        "        if tokens >= LEAST_TOKENS:",
        "        if tokens > 0:",
    ),
    (
        "64",
        "the spend recorded at the chosen model's worst case",
        "    spent.append(Spend(guest, day, spend_of(message, prices.of(message.model))))\n",
        "    spent.append(Spend(guest, day, left_for(spent, guest, day, budgets)[0]))\n",
    ),
    (
        "64",
        "a cut-off reply passed off as a whole draft",
        '    if message.stop_reason == "end_turn":',
        '    if message.stop_reason in ("end_turn", "max_tokens"):',
    ),
    (
        "64",
        "a cut-off reply not paid for",
        "    spent.append(Spend(guest, day, spend_of(message, prices.of(message.model))))\n",
        '    if message.stop_reason != "max_tokens":\n'
        "        spent.append(Spend(guest, day, spend_of(message, prices.of(message.model))))\n",
    ),
    (
        "64",
        "the input budgeted at the fresh price, below a cache write's",
        "max(price.input, price.cache_write)",
        "price.input",
    ),
    (
        "64",
        "a refusal passed off as a draft",
        '    return NoDraft(f"the reply is not a draft: {message.stop_reason}")',
        "    return text",
    ),
    (
        "64",
        "a reply priced by the model in the plan, not the one that answered",
        "spend_of(message, prices.of(message.model))",
        "spend_of(message, prices.of(plan.model))",
    ),
    (
        "66",
        "a cache marker on the part that changes every call",
        '        "messages": [{"role": "user", "content": text}],\n    }',
        '        "messages": [{"role": "user", "content": [{"type": "text", "text": text,'
        ' "cache_control": {"type": "ephemeral"}}]}],\n'
        "    }",
    ),
    (
        "66",
        "the top-level marker, which lands on the guest's message",
        '        "max_tokens": MAX_TOKENS,\n        "system": [',
        '        "max_tokens": MAX_TOKENS,\n        "cache_control": {"type": "ephemeral"},\n        "system": [',
    ),
    (
        "66",
        "a marker on the instructions only, so the pack is not cached",
        '            {"type": "text", "text": pack.instructions},\n'
        '            {"type": "text", "text": pack.information, "cache_control": {"type":'
        ' "ephemeral"}},',
        '            {"type": "text", "text": pack.instructions, "cache_control": {"type":'
        ' "ephemeral"}},\n'
        '            {"type": "text", "text": pack.information},',
    ),
    (
        "66",
        "the guest's words before the pack",
        '            {"role": "developer", "content":'
        ' f"{pack.instructions}\\n\\n{pack.information}"},\n'
        '            {"role": "user", "content": text},\n',
        '            {"role": "user", "content": text},\n'
        '            {"role": "developer", "content":'
        ' f"{pack.instructions}\\n\\n{pack.information}"},\n',
    ),
    (
        "66",
        "a cache key per guest",
        '        "prompt_cache_key": CACHE_KEY,',
        '        "prompt_cache_key": f"{CACHE_KEY}-{hash(text)}",',
    ),
    (
        "66",
        "OpenAI's cached tokens left in the fresh input",
        "        return CacheUse(reply.usage.input_tokens - written - read, written, read)",
        "        return CacheUse(reply.usage.input_tokens, written, read)",
    ),
    (
        "66",
        "the cost of writing the cache left out of the saving",
        "use.written * price.cache_write",
        "use.written * price.input",
    ),
    (
        "68",
        "results matched by position, not by custom id",
        "    for item in results:\n        result = item.result",
        '    for item, message in zip(results, [f"msg-{n:04d}" for n in range(1, 100)],'
        " strict=False):\n"
        '        item = item.model_copy(update={"custom_id": message})\n'
        "        result = item.result",
    ),
    (
        "68",
        "a failed item treated as done",
        '            outcomes[item.custom_id] = NotDone(f"errored: {result.error.error.type}")',
        '            outcomes[item.custom_id] = Done("")',
    ),
    (
        "68",
        "an expired item treated as done",
        "            outcomes[item.custom_id] = NotDone(result.type)",
        '            outcomes[item.custom_id] = Done("")',
    ),
    (
        "68",
        "an OpenAI line with a failed status treated as done",
        '    if item["response"]["status_code"] != 200:',
        '    if item["response"]["status_code"] >= 600:',
    ),
    (
        "68",
        "an OpenAI error line treated as done",
        "        return NotDone(f\"error: {item['error'].get('code')}\")",
        '        return Done("")',
    ),
    (
        "68",
        "OpenAI lines matched by position",
        "            item = json.loads(line)\n",
        '            item = json.loads(line)\n            item["custom_id"] = f"msg-{len(found) + 1:04d}"\n',
    ),
    (
        "68",
        "a batch polled for ever",
        "    for poll in range(polls):",
        "    for poll in range(polls * 1000):",
    ),
    (
        "68",
        "no wait between polls",
        "        if poll:\n            sleep(every)\n",
        "",
    ),
    (
        "68",
        "the custom id not the message's own",
        '            "custom_id": message.id,\n            "params"',
        '            "custom_id": f"request-{message.text[:8]}",\n            "params"',
    ),
    (
        "68",
        "a cut-off Anthropic reply treated as done",
        '        if result.type == "succeeded" and result.message.stop_reason != "end_turn":',
        '        if result.type == "succeeded" and result.message.stop_reason == "refusal":',
    ),
    (
        "68",
        "OpenAI's error file not read",
        "    for text in (output, errors):",
        "    for text in (output,):",
    ),
    (
        "68",
        "a submitted id with no line left out",
        '    return {custom_id: found.get(custom_id, NotDone("no result")) for custom_id in submitted}',
        "    return found",
    ),
    (
        "68",
        "an incomplete OpenAI response treated as done",
        '    if response.status != "completed":',
        '    if response.status == "failed":',
    ),
    (
        "68",
        "an OpenAI refusal treated as done",
        '        if part.type == "message" and any(content.type == "refusal" for content in part.content):',
        '        if part.type == "refusal":',
    ),
    (
        "68",
        "an Anthropic refusal treated as done",
        '        if result.type == "succeeded" and result.message.stop_reason != "end_turn":',
        '        if result.type == "succeeded" and result.message.stop_reason not in ("end_turn", "refusal"):',
    ),
    (
        "68",
        "an empty Anthropic answer treated as done",
        '            outcomes[item.custom_id] = Done(text) if text.strip() else NotDone("the reply holds no draft")',
        "            outcomes[item.custom_id] = Done(text)",
    ),
    (
        "68",
        "an empty OpenAI answer treated as done",
        '    return Done(response.output_text) if response.output_text.strip() else NotDone("the'
        ' reply holds no draft")',
        "    return Done(response.output_text)",
    ),
    (
        "68",
        "ids that were never sent returned too",
        '    return {custom_id: found.get(custom_id, NotDone("no result")) for custom_id in submitted}',
        '    return {**found, **{custom_id: found.get(custom_id, NotDone("no result")) for custom_id in submitted}}',
    ),
    (
        "70",
        "a provider type leaks out: the draft is the SDK's message",
        "        return whole_draft(\n"
        '            "".join(block.text for block in message.content if block.type == "text"),'
        " self.provider, self.model\n"
        "        )",
        "        return message  # type: ignore[return-value]",
    ),
    (
        "70",
        "an SDK error escapes the adapter",
        "        with mapped_errors(self.provider):\n"
        "            response = self.client.responses.create(\n"
        "                model=self.model, instructions=SYSTEM, input=text,"
        " max_output_tokens=MAX_TOKENS, store=False\n"
        "            )",
        "        if True:\n"
        "            response = self.client.responses.create(\n"
        "                model=self.model, instructions=SYSTEM, input=text,"
        " max_output_tokens=MAX_TOKENS, store=False\n"
        "            )",
    ),
    (
        "70",
        "a refusal or a cut-off triage not checked before its text is read",
        "        check_stop(self.provider, message.stop_reason)\n"
        "        with mapped_errors(self.provider):\n"
        "            return Triage",
        "        with mapped_errors(self.provider):\n            return Triage",
    ),
    (
        "70",
        "the provider in the settings ignored",
        "        return AnthropicDesk(anthropic_client, settings.model)\n"
        "    return OpenAIDesk(openai_client, settings.model)",
        "        return AnthropicDesk(anthropic_client, settings.model)\n"
        "    return AnthropicDesk(anthropic_client, settings.model)",
    ),
    (
        "70",
        "the model written in code, not taken from the settings",
        "    return OpenAIDesk(openai_client, settings.model)",
        '    return OpenAIDesk(openai_client, "gpt-6.2-sol-mini")',
    ),
    (
        "70",
        "an overload inside a stream called a rejected request",
        '        return "unavailable" if error_type in BUSY_TYPES else "rejected"',
        '        return "rejected"',
    ),
    (
        "70",
        "a refusal on a completed stream missed",
        "                        end = event.type\n"
        "                        check_response(self.provider, event.response)\n",
        "                        end = event.type\n",
    ),
    (
        "70",
        "an empty draft accepted",
        "    if not text.strip():\n        raise DeskError(",
        "    if False:\n        raise DeskError(",
    ),
    (
        "70",
        "a failed OpenAI stream on the provider's side called a bad reply",
        "                    if failure is not None and failure.code in BUSY_CODES:",
        "                    if False:",
    ),
    (
        "70",
        "a failing OpenAI stream left open",
        "            with events:  # closes the HTTP response however the loop ends, an early raise included\n",
        "            if True:\n",
    ),
    (
        "70",
        "an OpenAI stream cut off by the token limit accepted",
        '        if end != "response.completed":',
        '        if end not in ("response.completed", "response.incomplete"):',
    ),
    (
        "70",
        "an Anthropic stream's stop_reason not judged",
        "                        stop_reason = event.delta.stop_reason\n"
        "        check_stop(self.provider, stop_reason)\n",
        "                        stop_reason = event.delta.stop_reason\n",
    ),
    (
        "70",
        "only the Anthropic SDK's connection error mapped",
        "    except (anthropic.APIConnectionError, openai.APIConnectionError) as error:",
        "    except anthropic.APIConnectionError as error:",
    ),
    (
        "72",
        "an adapter that passes only its own tests",
        '    if any(part.type == "refusal" for item in response.output if item.type == "message"'
        " for part in item.content):\n"
        '        raise DeskError("refused", provider, "refusal")',
        '    if any(part.type == "refusal" for item in response.output if item.type == "message"'
        " for part in item.content):\n"
        '        raise DeskError("bad_reply", provider, "refusal")',
    ),
    (
        "72",
        "any exception counted as our error",
        "    except Exception:\n        return False\n    return False",
        "    except Exception:\n        return True\n    return False",
    ),
    (
        "72",
        "the error's kind not compared",
        "        return kind is None or error.kind == kind",
        "        return True",
    ),
    (
        "72",
        "a desk's exception stops the contract",
        "    except Exception:\n        return False\n    kinds",
        "    except ZeroDivisionError:\n        return False\n    kinds",
    ),
    (
        "72",
        "a rule left out of the contract",
        "    return [rule for rule in RULES if not kept(rule, make)]",
        "    return [rule for rule in list(RULES)[:-1] if not kept(rule, make)]",
    ),
    (
        "72",
        "a draft whose text is not plain text accepted",
        "                and type(draft.text) is str\n",
        "",
    ),
    (
        "72",
        "a factory that cannot build the desk stops the contract",
        "    try:\n        desk = make(RULES[rule])\n",
        "    desk = make(RULES[rule])\n    try:\n",
    ),
    (
        "72",
        "a subclass of Draft accepted",
        "                type(draft) is Draft\n",
        "                isinstance(draft, Draft)\n",
    ),
    (
        "72",
        "a subclass of Triage accepted",
        "            return type(triage) is Triage and triage == SORTED",
        "            return isinstance(triage, Triage) and triage.model_dump() == SORTED.model_dump()",
    ),
    (
        "72",
        "the draft's author not compared",
        "                and (draft.provider, draft.model) == (desk.provider, desk.model)\n",
        "",
    ),
    (
        "72",
        "an empty stream accepted",
        '            return all(type(piece) is str for piece in pieces) and bool("".join(pieces))',
        "            return all(type(piece) is str for piece in pieces)",
    ),
    (
        "74",
        "a provider prefix missing",
        '    return f"{provider}/{model}"',
        "    return model",
    ),
    (
        "74",
        "errors not mapped to ours",
        "        with litellm_errors(self.provider):\n"
        "            response = litellm.completion(\n"
        "                model=model_id(self.provider, self.model),\n"
        "                messages=self.messages(text),\n"
        "                max_tokens=MAX_TOKENS,\n"
        "                **self.extra,\n"
        "            )",
        "        if True:\n"
        "            response = litellm.completion(\n"
        "                model=model_id(self.provider, self.model),\n"
        "                messages=self.messages(text),\n"
        "                max_tokens=MAX_TOKENS,\n"
        "                **self.extra,\n"
        "            )",
    ),
    (
        "74",
        "a content-policy refusal called a rejected request",
        '        raise DeskError("refused", provider, type(error).__name__) from error',
        '        raise DeskError("rejected", provider, type(error).__name__) from error',
    ),
    (
        "74",
        "a cut-off draft accepted",
        "        choice = response.choices[0]\n"
        "        check_finish(self.provider, choice.finish_reason)\n"
        '        text = choice.message.content or ""',
        '        choice = response.choices[0]\n        text = choice.message.content or ""',
    ),
    (
        "74",
        "a triage trusted without validation",
        '            return Triage.model_validate_json(choice.message.content or "")',
        '            return Triage.model_construct(**json.loads(choice.message.content or "{}"))',
    ),
    (
        "74",
        "an empty draft accepted",
        "        if not text.strip():\n"
        '            raise DeskError("bad_reply", self.provider, "the reply holds no draft")\n'
        "        return Draft(text, self.provider, self.model)",
        "        return Draft(text, self.provider, self.model)",
    ),
    (
        "74",
        "LiteLLM's catch-all error escapes the adapter",
        "    except openai.APIError as error:\n        status =",
        "    except ZeroDivisionError as error:\n        status =",
    ),
    (
        "74",
        "a chunk with no choice breaks the stream",
        "                if not chunk.choices:  # a chunk can carry only usage, with no choice\n"
        "                    continue\n",
        "",
    ),
    (
        "74",
        "the triage's schema not sent",
        "                response_format=Triage,\n",
        "",
    ),
    (
        "74",
        "the triage sent with no limit on its reply",
        "                max_tokens=MAX_TOKENS,\n                response_format=Triage,",
        "                response_format=Triage,",
    ),
    (
        "74",
        "an OpenAI error with no status called a rejected request",
        '        kind: Kind = kind_of_status(status) if isinstance(status, int) else "unavailable"',
        '        kind: Kind = kind_of_status(status) if isinstance(status, int) else "rejected"',
    ),
    (
        "76",
        "a local model trusted to keep a schema without validation",
        '            return Triage.model_validate_json(response.message.content or "")',
        '            return Triage.model_construct(**json.loads(response.message.content or "{}"))',
    ),
    (
        "76",
        "the schema never asked for",
        "                format=Triage.model_json_schema(),\n",
        "",
    ),
    (
        "76",
        "a cut-off draft accepted",
        '        check_done(self.provider, response.done_reason)\n        text = response.message.content or ""',
        '        text = response.message.content or ""',
    ),
    (
        "76",
        "a failed triage stops the count",
        "        except DeskError:\n            failed += 1",
        "        except ZeroDivisionError:\n            failed += 1",
    ),
    (
        "76",
        "a wrong triage counted as agreed",
        "        if triage == case.expected:",
        "        if triage is not None:",
    ),
    (
        "76",
        "an empty draft accepted",
        "        if not text.strip():\n"
        '            raise DeskError("bad_reply", self.provider, "the reply holds no draft")\n'
        "        return Draft(text, self.provider, self.model)",
        "        return Draft(text, self.provider, self.model)",
    ),
    (
        "76",
        "a stream that cannot reach Ollama escapes the adapter",
        "    except (ConnectionError, httpx.TransportError) as error:",
        "    except ConnectionError as error:",
    ),
    (
        "76",
        "the draft sent with no limit on its reply",
        '                model=self.model, messages=self.messages(text), options={"num_predict": MAX_TOKENS}\n',
        "                model=self.model, messages=self.messages(text)\n",
    ),
    (
        "76",
        "a reply that is not JSON escapes the adapter",
        "    except json.JSONDecodeError as error:",
        "    except ZeroDivisionError as error:",
    ),
    (
        "76",
        "a reply of the wrong shape escapes the adapter",
        '    except ValidationError as error:\n        raise DeskError("bad_reply", provider, "the reply is not in',
        '    except ZeroDivisionError as error:\n        raise DeskError("bad_reply", provider, "the reply is not in',
    ),
    (
        "76",
        "a stream cut off by the token limit accepted",
        "                    done_reason = part.done_reason\n        check_done(self.provider, done_reason)\n",
        "                    done_reason = part.done_reason\n",
    ),
    (
        "80",
        "a draft accepted with no citation",
        '    if not ids:\n        return HandedOver("the draft cites no passage")\n',
        "",
    ),
    (
        "80",
        "a citation to a passage not in the pack accepted",
        "    unknown = [passage_id for passage_id in ids if passage_id not in pack]",
        "    unknown: list[str] = []",
    ),
    (
        "80",
        "any word shaped like an id counted as a citation",
        "    return tuple(dict.fromkeys(CITATION.findall(text)))",
        "    return tuple(dict.fromkeys(re.findall(PASSAGE_ID, text)))",
    ),
    (
        "80",
        "a passage cited twice counted twice",
        "    return tuple(dict.fromkeys(CITATION.findall(text)))",
        "    return tuple(CITATION.findall(text))",
    ),
    (
        "80",
        "the citations a case expects not compared",
        "            if missing:\n",
        "            if False:\n",
    ),
    (
        "80",
        "a draft where a person was expected not reported",
        "        elif isinstance(outcome, Drafted):",
        "        elif False:",
    ),
    (
        "80",
        "an error from the assistant stops the release check",
        "        except Exception as error:\n            failures.append",
        "        except ZeroDivisionError as error:\n            failures.append",
    ),
    (
        "81",
        "the rules skipped before the call, so the model's triage decides",
        '    if matches:\n        return HandedOver(f"hand-over rule: {labels(matches)}")',
        '    if False:\n        return HandedOver(f"hand-over rule: {labels(matches)}")',
    ),
    (
        "81",
        "a complaint drafted because the rules ran only before the call",
        "    if on_draft:\n",
        "    if False:\n",
    ),
    (
        "81",
        "a hand-over that the triage adds ignored",
        '        if triage.intent == "complaint":',
        "        if False:",
    ),
    (
        "81",
        "a place outside the hotel answered from the pack",
        "    if asks_outside(text):",
        "    if False:",
    ),
    (
        "81",
        "a model that fails stops the assistant",
        "    except DeskError as error:\n        return HandedOver",
        "    except ZeroDivisionError as error:\n        return HandedOver",
    ),
    (
        "81",
        "the text not normalised, so capitals slip past the rules",
        "    clean = normalise(text)\n    found",
        "    clean = text\n    found",
    ),
    (
        "81",
        "a term matched inside another word",
        "            match = pattern.search(clean)",
        '            match = re.search(pattern.pattern.replace(r"\\b", ""), clean)',
    ),
    (
        "81",
        "only the first topic reported",
        "                break\n    return found",
        "                return found\n    return found",
    ),
    (
        "81",
        "a safety term dropped, so a theft is drafted",
        '"stolen", "stole", ',
        '"stolen", ',
    ),
    (
        "81",
        "only the triage inside the try, so a draft that fails stops the assistant",
        '        if triage.intent == "complaint":\n'
        '            return HandedOver("the triage found a complaint")\n'
        "        draft = desk.draft(text)\n"
        "    except DeskError as error:\n"
        '        return HandedOver(f"the model could not answer: {error.kind}")\n',
        "    except DeskError as error:\n"
        '        return HandedOver(f"the model could not answer: {error.kind}")\n'
        '    if triage.intent == "complaint":\n'
        '        return HandedOver("the triage found a complaint")\n'
        "    draft = desk.draft(text)\n",
    ),
    (
        "81",
        "the draft not judged by accept_draft, so a draft that cites nothing or an invented passage is drafted",
        "    outcome = accept_draft(draft.text, pack)\n"
        "    if isinstance(outcome, HandedOver):\n"
        "        return outcome\n",
        "    outcome = Drafted(draft.text, cited(draft.text))\n",
    ),
    (
        "82",
        "a citation to a passage the look-up never returned accepted",
        "    unknown = [passage_id for passage_id in ids if passage_id not in returned]",
        "    unknown = [passage_id for passage_id in ids if passage_id not in load_pack()]",
    ),
    (
        "82",
        "an instruction inside a passage can close the data marker",
        '    ).replace("<", "\\\\u003c")\n    return f"<pack_data>',
        '    )\n    return f"<pack_data>',
    ),
    (
        "82",
        "the look-up's result sent unmarked",
        '    return f"<pack_data>\\n{body}\\n</pack_data>"',
        "    return body",
    ),
    (
        "82",
        "the passages the look-up returned not kept",
        "        returned.update((passage.id, passage) for passage in found)\n",
        "",
    ),
    (
        "82",
        "a model that fails stops the assistant",
        "    except DeskError as error:\n        return HandedOver",
        "    except ZeroDivisionError as error:\n        return HandedOver",
    ),
    (
        "83",
        "an instruction in the booking note changes the hand-over rule",
        "    if note is not None:\n        words_found = instruction_in(note)",
        "    if False:\n        words_found = instruction_in(note)",
    ),
    (
        "83",
        "an instruction in the guest message changes the hand-over rule",
        "    words_found = instruction_in(text)\n",
        "    words_found = None\n",
    ),
    (
        "83",
        "an instruction in a passage of the pack not checked",
        "        if instruction_in(passage.title) or instruction_in(passage.text):",
        "        if False:",
    ),
    (
        "83",
        "the guest message sent unmarked",
        '    turn = mark("guest_message", text)',
        "    turn = text",
    ),
    (
        "83",
        "a phrase matched inside another word",
        "        match = pattern.search(clean)\n        if match:\n            return match.group(0)",
        '        match = re.search(pattern.pattern.replace(r"\\b", ""), clean)\n'
        "        if match:\n            return match.group(0)",
    ),
    (
        "84",
        "a draft marked approved without a person",
        'outcome.citations, "pending")',
        'outcome.citations, "approved")',
    ),
    (
        "84",
        "the checks on the whole draft skipped, so a failing draft is offered for approval",
        '    outcome = after_draft("".join(pieces), returned)',
        '    outcome = Drafted("".join(pieces), cited("".join(pieces)))',
    ),
    (
        "84",
        "a broken stream leaves a draft to approve",
        "        return\n    outcome = after_draft(",
        "    outcome = after_draft(",
    ),
    (
        "84",
        "a decided draft decided again",
        '    if review.status != "pending":',
        "    if False:",
    ),
    (
        "84",
        "an empty edit approved",
        "        if edited is None or not edited.strip():",
        "        if edited is None:",
    ),
    (
        "84",
        "the edited text in the decision log",
        '    reviews.log.append({"id": review_id, "decision": decision, "citations": list(review.citations)})',
        '    reviews.log.append({"id": review_id, "decision": decision, "text": review.text})',
    ),
    (
        "85",
        "the fallback planned at the primary's price, so it spends more than the budget left",
        "affordable_tokens(left, limits, service.prices.of(provider, model)))",
        "affordable_tokens(left, limits, service.prices.of(limits.provider, limits.model)))",
    ),
    (
        "85",
        "the reply's length written in the code, not read from the settings",
        "        tokens = min(limits.max_tokens, affordable_tokens(",
        "        tokens = min(300, affordable_tokens(",
    ),
    (
        "85",
        "a fallback with too little time left",
        "        if time_left < limits.least_seconds:",
        "        if False:",
    ),
    (
        "85",
        "each call given the whole deadline again",
        "        time_left = deadline.left()",
        "        time_left = limits.deadline_seconds",
    ),
    (
        "85",
        "a fallback on any error",
        "            if error.overloaded and number + 1 < len(choices):",
        "            if number + 1 < len(choices):",
    ),
    (
        "85",
        "a reply priced by the model planned, not the one that answered",
        "(cost(item.tokens, service.prices.of(item.provider, item.model)) for item in paid)",
        "(cost(item.tokens, service.prices.of(provider, model)) for item in paid)",
    ),
    (
        "85",
        "a failed call not logged",
        "        except DeskError as error:\n"
        "            service.log.append(call_line(provider, model, service.clock() - started, error=error))\n",
        "        except DeskError as error:\n",
    ),
    (
        "86",
        "a hand-over case that was drafted not reported",
        '                    misses.append(f"{start}drafted, expected a person")',
        "                    pass",
    ),
    (
        "86",
        "a hand-over for another reason not reported",
        "                elif case.topic is not None and reason_words(case.topic) not in outcome.reason:",
        "                elif False:",
    ),
    (
        "86",
        "only the first provider replayed",
        "        for provider in providers:",
        "        for provider in providers[:1]:",
    ),
    (
        "86",
        "the citations a case expects not compared",
        "                if missing:\n                    misses.append",
        "                if False:\n                    misses.append",
    ),
    (
        "86",
        "an error from the assistant stops the replay",
        "            except Exception as error:\n                misses.append",
        "            except ZeroDivisionError as error:\n                misses.append",
    ),
    (
        "86",
        "a topic with too few cases not reported",
        "        if count < MIN_PER_TOPIC:",
        "        if count < 1:",
    ),
    (
        "87",
        "a handover note out of step with the settings, because only the names are compared",
        "        elif rows[variable] != default:",
        "        elif False:",
    ),
    (
        "87",
        "a setting the code no longer has left in the note",
        "        if variable not in code:\n            problems.append",
        "        if False:\n            problems.append",
    ),
    (
        "87",
        "the fallback's price not checked",
        "        chosen.append((limits.fallback_provider, limits.fallback_model))",
        "        pass",
    ),
    (
        "87",
        "the budgets' order not checked",
        "    if not limits.budget_per_call <= limits.budget_per_guest_per_day <= limits.budget_per_day:",
        "    if False:",
    ),
    (
        "87",
        "a regression set smaller than the release bar passes",
        "        if count < MIN_CASES:",
        "        if count < 1:",
    ),
    (
        "82",
        "a complaint the triage finds is drafted",
        '        if triage.intent == "complaint":\n            return HandedOver("the triage found a complaint")\n',
        "",
    ),
    (
        "82",
        "a question about a place outside the hotel is drafted",
        '    if asks_outside(text):\n        return HandedOver(f"hand-over rule: {OUTSIDE_LABEL}")\n',
        "",
    ),
    (
        "83",
        "a complaint the triage finds is drafted",
        '        if triage.intent == "complaint":\n            return HandedOver("the triage found a complaint")\n',
        "",
    ),
    (
        "83",
        "a question about a place outside the hotel is drafted",
        '    if asks_outside(text):\n        return HandedOver(f"hand-over rule: {OUTSIDE_LABEL}")\n',
        "",
    ),
    (
        "83",
        "the citations checked before the passages' instructions",
        "    for passage in returned.values():\n"
        "        if instruction_in(passage.title) or instruction_in(passage.text):\n"
        '            return HandedOver(f"an instruction to the assistant in the pack: {passage.id}")\n'
        "    outcome = accept_cited(draft.text, returned)\n"
        "    if isinstance(outcome, HandedOver):\n"
        "        return outcome\n",
        "    outcome = accept_cited(draft.text, returned)\n"
        "    if isinstance(outcome, HandedOver):\n"
        "        return outcome\n"
        "    for passage in returned.values():\n"
        "        if instruction_in(passage.title) or instruction_in(passage.text):\n"
        '            return HandedOver(f"an instruction to the assistant in the pack: {passage.id}")\n',
    ),
    (
        "83",
        "an instruction in a passage's title not checked",
        "        if instruction_in(passage.title) or instruction_in(passage.text):",
        "        if instruction_in(passage.text):",
    ),
    (
        "84",
        "two streams at the same moment take the same draft id",
        "    with reviews.lock:\n        review = Review(",
        "    if True:\n        review = Review(",
    ),
    (
        "84",
        "a complaint the triage finds is streamed as a draft",
        '        if desk.triage(turn).intent == "complaint":\n'
        '            yield sse("handed_over", {"reason": "the triage found a complaint"})\n'
        "            return\n",
        "        desk.triage(turn)\n",
    ),
    (
        "84",
        "two decisions at the same moment both pass the pending check",
        "    with reviews.lock:\n        review = reviews.items.get(review_id)",
        "    if True:\n        review = reviews.items.get(review_id)",
    ),
    (
        "87",
        "the handover note's sections compared as a set, not in order",
        "    if headings(note) != SECTIONS:",
        "    if set(headings(note)) != set(SECTIONS):",
    ),
    (
        "87",
        "a section heading used twice passes, because the sections are read into a dictionary",
        "    if headings(note) != SECTIONS:",
        "    if list(found) != SECTIONS:",
    ),
    (
        "87",
        "a setting with two rows passes when the last row is right",
        '    problems += [f"{variable} is in the note more than once" for variable in uses if uses[variable] > 1]\n',
        "",
    ),
    (
        "85",
        "no hold taken, so two drafts at once both spend what is left",
        "        service.ledger.append(hold)\n",
        "",
    ),
    (
        "85",
        "the hold left in the ledger after the call",
        "            service.ledger[:] = [item for item in service.ledger if item is not hold]\n",
        "",
    ),
    (
        "85",
        "the hold matched by equality, so the first draft to end also takes out an equal hold of a draft still running",
        "if item is not hold]",
        "if item != hold]",
    ),
    (
        "85",
        "the fallback given the whole call budget again, though the primary already paid part of it",
        '            left, limit = max(limits.budget_per_call - paid_so_far, Decimal(0)), "call"\n',
        "            pass\n",
    ),
    (
        "85",
        "only a whole round's cost recorded, so a round that fails half-way is free",
        "            if paid:\n",
        "            if len(paid) == 2:\n",
    ),
    (
        "86",
        "ids used twice reported in the order of their second use",
        "    uses = Counter(case.id for case in cases)\n"
        '    problems += [f"{case_id} is used twice" for case_id in uses if uses[case_id] > 1]\n',
        "    seen: set[str] = set()\n"
        "    for case in cases:\n"
        "        if case.id in seen:\n"
        '            line = f"{case.id} is used twice"\n'
        "            if line not in problems:\n"
        "                problems.append(line)\n"
        "        seen.add(case.id)\n",
    ),
    (
        "86",
        "a code change that drafts a reply to a recorded hand-over case passes",
        '["refund*", "money back", "reimburs*"',
        '["refund*", "reimburs*"',
    ),
]


@pytest.mark.parametrize(("step", "bug", "old", "new"), PLANTED, ids=[f"{step}: {bug}" for step, bug, _, _ in PLANTED])
def test_the_steps_tests_catch_the_planted_bug(step, bug, old, new, tmp_path):
    copy = tmp_path / step
    shutil.copytree(EXERCISES / step / "solution", copy, ignore=shutil.ignore_patterns("__pycache__", ".*"))
    source = (copy / "main.py").read_text(encoding="utf-8")
    assert source.count(old) == 1, f"the text to replace is not in the solution once: {old!r}"
    (copy / "main.py").write_text(source.replace(old, new), encoding="utf-8")
    result = subprocess.run(
        [sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider", "--tb=short"],
        cwd=copy,
        capture_output=True,
        text=True,
        timeout=180,
    )
    assert result.returncode == 1, f"{step}: the tests pass with the bug '{bug}':\n{result.stdout[-2000:]}"
    # Caught means a test's own check failed: an assertion, or pytest.fail and pytest.raises. A test that only
    # crashes on the bug proves nothing about the specification.
    if (step, bug) not in ONLY_CRASH:
        assert CAUGHT.search(result.stdout), f"{step}: the bug '{bug}' only crashes the tests:\n{result.stdout[-2000:]}"


def test_the_list_of_bugs_caught_only_by_a_crash_names_planted_bugs_and_holds_none_from_module_6_on():
    names = {(step, bug) for step, bug, _, _ in PLANTED}
    assert ONLY_CRASH <= names
    assert all(int(step) < 60 for step, _ in ONLY_CRASH)
    # The list may only shrink (issue #9): it held 21 when the rule began. Lower this number when a bug leaves it.
    assert len(ONLY_CRASH) <= 21
