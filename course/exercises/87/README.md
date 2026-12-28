# Delivery and handover

## Concept

Step 8.7 leaves an assistant that keeps every rule on 104 recorded conversations, on your computer. A forward deployed engineer's work ends with the customer's team running it, changing it and trusting it after you have gone. Course 1's [step 6.8](https://github.com/IcodeNet/icode-course-fde-python/blob/main/course/exercises/67/README.md) delivers a service with three things: a pre-flight check, a CI workflow and a handover note. This step delivers the assistant the same way, with what is new for a model-backed service: settings that can make every call fail or overspend, a regression set that must stay the release bar, and a note whose table of settings must never drift from the code. The steps of this module build the assistant's parts and test each one: step 8.4's assistant, step 8.5's staff screen and step 8.6's limits. Joining the screen and the limits into one service is left to you, and the handover note describes that service.

## Theory

**A pre-flight check.** `preflight(limits, prices, pack, cases)` says, before the assistant takes a message, everything that would make it fail in a way no test sees: the pack does not load (step 8.1's errors, in its words); a model in the settings has no price, so step 8.6 could not plan a call; the fallback is the primary again; the deadline leaves no time for a call; `max_tokens` is below the shortest useful reply; the budgets are not in order (one call's at most a guest's day, at most the hotel's day); the regression set does not load or is smaller than the release bar. `python main.py check` (given) reads the settings as the service would, prints each problem with the note's problems, and exits with 1, so a release script stops on it.

**The handover note, kept in step.** `HANDOVER.md` (given) is for the people who run the assistant after you: what it does and when it hands over, how to run it, every setting, how to operate it, and its known limits, in five sections. Its "Configure it" table has one row per setting, with its variable and its default. `note_problems` reads the note as code reads it: the five sections in order, each heading used once; no setting with more than one row in the table; every setting of `Limits` in the table with the default the code has; and no row for a setting the code no longer has. Change a default in `Limits`, and the tests fail until the note says the same. A note that tells the night manager the deadline is ten seconds when it is eight is worse than no note.

**The CI workflow.** `ci.yml` (given) is course 1's step 6.8 workflow for this project: on every push and pull request, with read-only access and a time limit, its actions pinned to commits, and each check through the locked environment: `uv sync --locked`, ruff, mypy in strict mode, `python main.py check` and `pytest`, which in the assistant's repository holds the regression set of step 8.7. Course 1's step 6.8 explains each line and its sources; this step's tests read the file as GitHub would and check that every one of those commands is there. It needs no key: every test plays the model, so the workflow has no secret to leak. The workshop does not show hidden folders, so the file sits here as `ci.yml`; in the assistant's repository it goes in `.github/workflows/ci.yml`.

**The known limits, said plainly.** The note ends with what the assistant does not do: English word lists, citations that do not prove each sentence, a phrase check that catches plain instructions only, a replay that cannot judge a new prompt, and a budget plan built on an input estimate. Each is in a lesson of this module. Saying them is what lets the hotel trust the rest, as the demo's own "Limits" section does.

## Check questions

```question
id: preflight-price
prompt: The hotel sets ACME_DESK_FALLBACK_MODEL to a model that prices.json does not list. Why stop the release?
options:
  - Because the fallback is never used
  - Because step 8.6 plans every call at its model's price, so the first overloaded primary would leave the assistant with a fallback it cannot plan
  - Because a model must be listed to be called
answer: Because step 8.6 plans every call at its model's price, so the first overloaded primary would leave the assistant with a fallback it cannot plan
explanation: >-
  The failure would come on the busiest day, when the primary is overloaded. The pre-flight check finds it before the
  first guest message.
```

```question
id: note-default
prompt: A developer changes the deadline from 8 to 6 seconds in Limits and forgets the note. What happens?
options:
  - Nothing until someone reads the note
  - The tests and python main.py check report that the note says 8.0 and the code says 6.0, and CI fails
  - The note is rewritten from the code
answer: The tests and python main.py check report that the note says 8.0 and the code says 6.0, and CI fails
explanation: >-
  note_problems compares every row with the code's defaults, so the note cannot fall behind without someone seeing it.
```

```question
id: ci-no-key
prompt: Why does the assistant's CI workflow need no provider key?
options:
  - Because GitHub provides one
  - Because every test plays the model with recorded replies, so nothing in CI calls a provider or costs money
  - Because CI skips the tests that call models
answer: Because every test plays the model with recorded replies, so nothing in CI calls a provider or costs money
explanation: >-
  A key in a workflow is one more secret to guard. A suite that needs none runs on every change, for every fork, at no
  cost.
```

```question
id: limits-section
prompt: In your own words, why does the handover note list what the assistant does not do?
answer: >-
  So that the team knows where to watch: a sensitive message in words the lists lack, a draft sentence its passage does
  not support, a new prompt the replay cannot judge. Stating the limits is what makes the claims about the rest
  believable.
explanation: >-
  A team that learns a limit from an incident stops trusting the assistant; a team that read it in the note knows what
  the person approving each draft is there for.
```

## Hands-on

`main.py` holds step 8.6's `Limits`, the price list, the pack and the regression set's counter, `setting_lines`, `sections` and `check`; `HANDOVER.md` and `ci.yml` are given. Read `test_main.py` first, then write two functions:

- `preflight(limits, prices, pack, cases)`: every reason not to start, in order;
- `note_problems(note)`: every way the note is out of step with the code.

Press **Run tests**. Red at the start is normal.

**Then run it.** In your second terminal, in the `course` folder:

```sh
source .venv/bin/activate
cd .workshop/tracks/python/playgrounds/87   # this step's folder: 87 is step 8.8
python main.py check                         # ready to start
ACME_DESK_MAX_TOKENS=50 python main.py check # problem: max_tokens is below least_tokens
```

On Windows, set the variable with `set` in Command Prompt or `$env:` in PowerShell, as in course 1's step 2.3.

**Take it with you.** Steps 8.3 to 8.8 together are the assistant. To make it a repository of your own, start from course 1's step 6.8: its `pyproject.toml` and `uv lock` give the locked environment, `ci.yml` goes in `.github/workflows/`, and this step's tests read the workflow from there when there is no `ci.yml` beside them.

## Recap and next

A pre-flight check that names every setting that cannot work, a CI workflow that runs every check and the regression set on every change with no key, and a handover note that the code keeps honest. **Next:** the Module 8 recap, and the end of the course.
