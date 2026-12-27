# MIRA - Mentored Interactive Roleplay Assisstant

## Software disclaimer

MIRA was developed for my use as a teaching tool. While a great deal of care was
taken to ensure the user-facing application is a smooth and effective
experience, The codebase was not developed with much thought to use by other
people and AI was used extensively in the code development and documentation.
The software is made available as-is for use by anyone who wishes to do so.
However, what documentation is present (other than this README) is largely
written by AI and may be out of date.

## What is MIRA?

MIRA is a teaching tool designed to support students learning to program. MIRA
includes templates for exercises that students complete with AI roleplaying
partners to learn programming concepts.

In addition to providing an application through which students can complete 
instructor-authored exercises, MIRA tracks the learning progress of each student
against instructor-defined learning objectives. MIRA allows students to track
their learning progress and to identify stronger or weaker areas to help them to
focus their efforts.

### What programming languages does MIRA support?

Currently, MIRA supports exercises using Python and Bash.

### What kind of activities can students complete in MIRA?

MIRA has six distinct kinds of activities that students can use. Those exercises
are described in more detail in [the dedicated documentation folder](docs/session-kinds)

* TA Office hours - explain a concept to an AI role playing as a confused
student.
* Pair coding - Write code while discussing it with an AI partner.
* Broken code - Diagnose the issue with a code snippet, then fix it.
* Predict and run - Predict the output or result of a code snippet.
* AI-assisted development - instruct an AI to write some code, then assess
whether the code is correct using a Bash terminal, but without seeing the code.
* Mentor chat - Discuss concepts or details of any completed exercises freely
with an AI that can see all student learning progress and create custom
exercises.

### How are course data organized within MIRA?

Data within MIRA are structured within a course. A course is comprised of one or
more modules, where each module might relate to a topic or unit of material in
the related in-person course. Any exercises and learning resources an instructor
creates are associated with a module. 

The relationship among a course, modules, and other data might be represnted as
follows

```
MyCourse
├── Module1
│   ├── Exercises
│   ├── LearningObjectives
│   ├── ClassHandouts
│   └── Assignments
├── Module 2
│   ├── ...
...
```

As the above structure shows, in addition to Exercises, MIRA supports other
course data: learning objectives, class handouts, and assignments. The purpose
of each of the kinds of course data and how they are created and used is
described in the [documentation on course authoring](docs/authoring). Briefly:

* Learning objectives are intended learning outcomes of each module. They are
associated with concrete observable actions, called "mastery criteria" which
would demonstrate their completion.
* Class handouts are text documents including the material covered in class
associated with each module.
* Assignments are the text of instructions provided for any assignments
associated with the module. Example solutions can also be provided and
date-gated to allow review after the assignment deadline.

### How does MIRA track student learning?

MIRA uses learning objectives and their associated mastery criteria to label
observed events in student exercises. The details of how MIRA tracks the
learning of students is described in [the documentation page.](docs/learning-profile/the-learning-profile.md)

Briefly, the transcript of students exercises is assessed against course
learning objectives and any event that relates to an objective is recorded.
Learning events include demonstrations of mastery criteria and misconceptions
relating to an objective. The learning profile of a student is built by rolling
up all learning events into a per-objective label such as "mastered", "not
observed", or "partial".

## Running the Application

Before running the application for the first time, you must perform a few setup
steps.

1. make a copy of the `backend/.env.example` to `backend/.env` and, within the
.env file, populate the following fieds
  1.  The admin password. This will be set in the database when you first run
  the application
  2. Set a JWT secret as `MIRA_JWT_SECRET`. To generate one, you can use
  `python3 -c "import secrets; print(secrets.token_hex(32))"`
  3. Set your AI proider API key.
    * If using the anthropic API, simply set your API key as `ANTHROPIC_API_KEY`
    and you are ready to use the service.
    * If using an openAI API, set `MIRA_LLM_PROVIDER=openai_responses` and set
    your API key as `OPENAI_API_KEY`.
2. Build a docker container to provide an environment for the execution of any
code. This can be a minimal environment to serve as the base used for simple
exercises. You can define and build additional container for use in other
exercises within the application. An example dockerfile is included and can be
built with `docker build -t mira-runner:1 backend/docker/mira-runner/`

After setting up the `.env` file, run the application by running the following

```bash
# Backend
cd backend
uv sync
uv run uvicorn mira.server:app --host localhost --port 8765 --reload

# Frontend (separate terminal)
cd frontend
npm install
npm run dev                   # server on http://localhost:5173
```
