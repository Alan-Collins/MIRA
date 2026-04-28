# Questions

## Running Code

Requires setting up container with software dependencies and mounted input files.

* How can code be executed to show terminal output?
* Should a persistent VM be kept running or should one be spun up when the user tries to run a command?
* How much latency is expected?
* How can a session be resumed later?

## Pair Coding Exercise

* When the human user is writing code, how should code changes be communicated to the LLM? Perhaps as a diff? Would the whole script be required?
* Should the LLM just send a diff to save token cost?
* How can the LLM be reliably controlled to be as helpful as desired? How many distinct levels of helpfulness can we achieve between incompetent and doing all the work for the human user? How variable will the LLM be based on user interactions?
* How much can we reasonably recapitulate a real IDE-based AI coding experience?
* How should the LLM be prompted to produce the desired behavior at different levels of competence?
* How can we provide a description of the extent of abilities for the LLM? For example, if it's a Python coding exercise but the human hasn't learned about Python classes yet.
* How can we determine if a signigicant learning event has occurred that should trigger a summary generation event?

## TA office hours exercise

* How can we best control the extent of understanding the LLM will present to the student?
* What is the best way to specify class material for the LLM to ask about?
* How clearly should we require that the user explains something for the LLM to consider it explained? How can we specify that threshold in the prompt of the LLM?
* How can we ensure that the LLM stays in character no matter what the user says?
* How can we determine if a signigicant learning event has occurred that should trigger a summary generation event?

## Supervisor AI

* How can we prompt this persona to behave in a consistent-feeling way under different exercise scenarios (e.g., helping with exercises vs one on one chat outside of an exercise)?
* How much should summaries be compressed when given as context?

## Summary generation

* How often do interactions need to be summarized?
* Is there a benefit to summarizing a conversation while the conversation is ongoing?
* Are there additional tags which should be added to capture important learning events/data?
* How much compression should be used to balance information, cost, and degraded performance from context bloat?
* How should users revisiting previous chats be handled? Should there be a point at which an exercise is considered finished (e.g., signal from LLM based on completion point definition or user click end button)? Should sessions only be summarized if this end is reached? Otherwise, what if a user part-finishes one exercise, does another, and then comes back - how should summaries handle that? 

## Manager interface

* How should the manager provide context for each persona? Perhaps bulk file uploads which are summarized behind the scenes along with a prompt?
* Would it be more effective to provide an LLM which discusses how a persona should behave and accepts files? This LLM could ask clarifying questions while building a prompt that can be used as context for the persona. How could we configure this to be effective?
* Would a supervisor AI with an individual user's overall summary be effective at communicating with a manager about that user's progress?
* What is the best way to organize exercises that the manager has created?
* How should exercises be published to the users?
* Which statistics would be valuable to a manager?

## Prompts

* How many distinct prompts are required and how many can be reused with programmatically populated data?
* Is it possible to cache system prompts to save on token costs?
* Are LLMs the best option for role playing partners or would more restricted SLMs (small language models) be more effective/cheaper/faster?
