# Requirements

Working list. Nothing is locked until its status is **confirmed**.

- **confirmed**: decided by the project lead
- **proposed**: a recommendation that still needs a yes
- **open**: needs a decision, an answer or a test first

This file is public. Persona content, vignettes and study design do not belong here.

## Language

| Requirement | Status |
|---|---|
| The interface is available in German and English, with a DE/EN switch as in `agent-ui` | confirmed |
| German is the default. English can be linked with `?lang=en` | default confirmed, link proposed |
| The switch changes the interface only (panels, buttons, messages), never the conversation | confirmed |
| The patient answers in the language the clinician speaks and follows a switch | confirmed, needs a test |
| German is the main language: German persona, prompts and tests come first | proposed |

`agent-ui` defaults to English and fixes the page language to `en`, so both need changing when we reuse its switch.

## Conversation

| Requirement | Status |
|---|---|
| Live voice conversation with one simulated patient | confirmed |
| Voice model: GPT-Realtime-2.1, speech in and speech out | proposed |
| The patient starts answering within about 1 second | proposed |
| The clinician can interrupt; long pauses and a quiet "hm" do not stop the patient | proposed |
| Ends after 30 minutes at the latest, enforced by the server. An end button is always visible | proposed |
| Microphone check before the start | proposed |
| Resumes with its context after a dropped connection | proposed |
| Whether the patient or the clinician speaks first | open |
| Whether a timer, live transcript or the info panels are visible during the conversation | open |

## Patient persona

| Requirement | Status |
|---|---|
| Written as a specification in its own versioned file, outside this repository | proposed |
| What participants see, what only the patient knows, and what neither is told are kept in separate files | proposed |
| The persona and prompt never reach the browser | proposed |
| Stays in role and never coaches the clinician | proposed |
| How much the patient says about sensitive details | open, clinicians decide |
| Whether the patient may ever step out of role | open, clinicians decide |

## Data

| Requirement | Status |
|---|---|
| Audio of both sides is stored. This is the critical data | confirmed |
| No live transcription of the clinician. Recordings can be transcribed later | confirmed |
| All processing and storage stays in the EU. No Global deployments | proposed |
| Data is stored under a code, without names or email addresses | proposed |
| How long recordings are kept, and who may access them | open |

## Access

| Requirement | Status |
|---|---|
| The pilot is not open to everyone who has the link | confirmed |
| A code is entered on the landing page. No full login system | confirmed |
| Each person gets their own code, checked by the server on every request | proposed |
| Attempts and sessions per code are limited, and the app has a daily budget | proposed |
| Panel texts are sent only after a valid code | proposed |

## Technology

| Requirement | Status |
|---|---|
| Pydantic AI runs the live voice session on the backend | confirmed |
| It sits behind one small module of our own, so it can be swapped for the plain `openai` package | proposed |
| Its version is pinned and frozen after the pilot | proposed |
| Its built-in transcription is switched off, because the default model is Global-only | proposed |

## Safety of participants

| Requirement | Status |
|---|---|
| Briefing before the conversation, debrief and support contacts afterwards | proposed |
| What happens if a participant reveals a crisis of their own | open, clinicians decide |
