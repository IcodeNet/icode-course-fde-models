A call to a hosted model takes five lines of Python, and in production those lines meet replies they were not written for: words around the JSON, answers cut off at the token limit, made-up values, an overloaded service, slow replies and a growing bill. This course teaches the code around the call, in Python, for a synthetic hotel, with every test offline and at no cost.

**The goal.** Call frontier models with the Anthropic and OpenAI SDKs the way production teams do: answers in a shape you can check, tools, streaming, retries and timeouts inside a deadline, token and cost limits, and a switch of provider or to a free local model, all tested on recorded replies.

**The main terms.**

| Term | The question it answers |
|---|---|
| Messages API and Responses API | What does a request to Anthropic or OpenAI look like, and what comes back? |
| Token and budget | What does a call cost, and how do we cap what we spend? |
| Structured output | How do we get an answer in a shape our code can check? |
| Tool use | How does the model ask our code to look something up, and who decides? |
| Streaming | How does a long reply reach the screen as it is written? |
| Retryable error, timeout and deadline | Which failures do we try again, and for how long? |
| Gateway and local model | How do we switch provider, or run a free model on our own computer? |
| Recorded reply | How do we test all of it with no network, no key and no money? |

**Where this course fits.** It is course 2 of the forward deployed AI engineer track, after [Production Python for AI engineers](https://github.com/IcodeNet/icode-course-fde-python), whose conventions it uses and does not teach again. [Course 3, MCP servers and agent skills for customer systems](https://github.com/IcodeNet/icode-course-fde-agents) comes next. Prompting itself is taught in [Prompt engineering with local models](https://github.com/IcodeNet/icode-course-prompt-engineering), and [LangChain and LangGraph](https://github.com/IcodeNet/langchain-langgraph-course) builds agents on the same ideas later on the path.

**What is ready:** Module 0, the opening and a first call that breaks; Module 1, the same request through both SDKs, recorded replies and conversation state; Module 2, answers in a shape you can check; Module 3, tools in a bounded loop; Module 4, the draft streamed to the front desk's screen; Module 5, failures handled inside one deadline, with retries, pacing, a fallback and one log line per call; Module 6, what calls cost, counted before sending, priced in a ledger, kept inside budgets, cached and batched; and Module 7, the provider as a setting, behind one interface that every adapter, LiteLLM and a free local model among them, is tested against. Module 8, the capstone, builds the acme-hotels guest message assistant ([icode-hotel-guest-assistant](https://github.com/IcodeNet/icode-hotel-guest-assistant)): the brief and the release bar, the hand-over rules in code, a pack look-up tool, guest text kept as data, the draft streamed to the staff screen for a person to approve, every limit in one place, a regression set of recorded conversations, and the delivery.

**Before you start:** you need course 1, or the same skills, and Python 3.12 or later from [python.org](https://www.python.org/downloads/) (`python3 --version` checks it). `npm run setup` installs the Anthropic and OpenAI SDKs and the course's tools into its own environment, and `npm run doctor` checks them. No API key is needed. Step 0.1, **Start here**, explains everything in full.

**Optional, free: a real model on your computer.** [Ollama](https://ollama.com/download) runs open models locally. No test needs it; step 1.3 uses it to record a real reply for free. `npm run local-model` checks it, starts it, and downloads the course's model, llama3.2; if Ollama is missing, it says how to install it.

**Not sure what is set up?** Run `npm run help` in the `course` folder. It shows what is done, explains each step and gives the next command. It changes nothing.

**New to Icode Workshop?** Watch the [short video](https://cdn.jsdelivr.net/gh/IcodeNet/Icode-workshop@bd0797be1fec09676fd2e42664b6fc4026d1062d/docs/video/workshop-how-it-works-90s.mp4) (1 minute 24 seconds).
