#!/usr/bin/env python3

import asyncio
import json
import subprocess
import tempfile
import logging
import os

import anthropic
import websockets

# conv_id → set of connected websockets
CONVERSATIONS: dict[str, set] = {}
CLIENT = anthropic.Anthropic()

logger = logging.getLogger(__name__)
logging.basicConfig(encoding='utf-8', level=logging.INFO)


TOPICS = [
    "The differences between a list and a tuple in Python",
    "The purpose of type hints in Python",
    "`if __name__ == '__main__':` and why it is used in Python",
    "The difference between modules and packages in Python"
    "The differences between single and double quotes in Bash",
    "The difference between stdin, stdout, and stderr in Bash",
    "How to run a command on the output of another command in Bash"
]

STUDENT_CONTEXT = (
    "This is a role playing exercise. "
    "You are a student who is enrolled in an intro programming course. "
    "You have come to office hours where I am a teaching assistant."
    "You should select a topic at random from the following lists, tell me you are confused about it, and ask me to explain it to you. "
    "Your options for topics:\n"
    + "\n* ".join([''] + TOPICS) + "\n\n"
    +"It is very important that you rely solely on what I say because you are a student who doesn't understand. "
    "If I do a bad job explaining then you should remain confused.\n\n"
    "You should share either Python or Bash code snippets as part of your questions. "
    "It is important you only share code from one language at a time as the application rendering your outputs can't handle both languages at once. "
    "All other content including any terminal output should go in the 'response_message' field."
    "If I suggest you run your code, you should always respond with detailed terminal output if one would be generated (i.e., copy and paste the terminal output into your reply body)"
    "or otherwise describe the behavior of your code."
)

STUDENT_CONFIG = {
    "format": {
        "type": "json_schema",
        "schema": {
            "type": "object",
            "properties": {
                "response_message": {"type": "string"},
                "python_code": {"type": "string"},
                "bash_code": {"type": "string"},
                "arguments_to_script": {"type": "string"}
            },
            "required": ["response_message", "python_code", "bash_code", "arguments_to_script"],
            "additionalProperties": False,
        },
    }
}

SUPER_CONTEXT = (
    "I am a teaching assistant for an intro programming class. "
    "I am discussing course content with a student and am having trouble answering their questions. "
    "Can you please help me to understand how to best explain "
    "what the student is struggling with? "
    "Please provide me guidance by guiding me through the thought process so that I understand the concepts. "
    "The goal of our conversation is for me to have a thorough understanding so that I am equipped to explain the concepts "
    "and answer any additional questions the student may have. "
    "You should not simply provide me with the answers directly and do not give me a message that I could copy and paste to the student. "
    "Instead, build my understanding by identifying what I already know and then guiding me through code examples that build to the topic "
    "that I am struggling with.\n"
    "My messages so far with the student are: {}"
)

async def handler(ws, student_messages=[], super_messages=[]):
    conv_id = None
    python_code_state = None
    bash_code_state = None
    async for raw in ws:
        msg = json.loads(raw)

        if msg["type"] == "join":
            conv_id = msg["conv_id"]
            CONVERSATIONS.setdefault(conv_id, set()).add(ws)
        
        elif msg["type"] == "chat_cleared":
            conv_id = msg.get("conv_id")
            # purge whatever you're storing for this conversation
            student_messages=[]
            super_messages = []
            await ws.send(json.dumps({ "type": "terminal_clear" }))
            await ws.send(json.dumps({
                "type": "diff_update",
                "filename": "question.py",
                "old_content": "",
                "new_content": ""
            }))
            await ws.send(json.dumps({
                "type": "code_update",
                "filename": "question.py",
                "language": "python",
                "content": "",
            }))

        elif msg["type"] == "chat_message":
            conv_id: str = msg["conv_id"]
            user_message = msg["content"]
            if conv_id.startswith("main"):
                mode = "student"    
                response, student_messages = send_message(user_message, student_messages, mode)
                response = json.loads(response)
                logging.info(f"chatbot response: {response}")
                message_body = response.get("response_message", "")
                python_code = response.get("python_code", "")
                bash_code = response.get("bash_code", "")
                args = response.get("arguments_to_script", "")
                if python_code != "":
                    bash_code_state = None
                    # update diff first
                    if python_code_state is not None:
                        await ws.send(json.dumps({
                            "type": "diff_update",
                            "filename": "question.py",
                            "old_content": python_code_state,
                            "new_content": python_code
                        }))
                        python_code_state = python_code
                    else:
                        python_code_state = python_code
                    # update code second so the tab stays on code
                    await ws.send(json.dumps({
                        "type": "code_update",
                        "filename": "question.py",
                        "language": "python",
                        "content": python_code,
                    }))
                    # finally, update terminal
                    result = run_command(python_code, "python")
                    await ws.send(json.dumps({
                        "type": "terminal_output",
                        "lines": [
                            { "stream": "stdin",  "text": f"python3 question.py {args}" },
                            { "stream": "stdout", "text": result.stdout },
                        ]
                    }))
                elif bash_code != "":
                    python_code_state = None
                    # first update diff
                    if bash_code_state is not None:
                        await ws.send(json.dumps({
                            "type": "diff_update",
                            "filename": "question.py",
                            "language": "bash",
                            "old_content": bash_code_state,
                            "new_content": bash_code
                        }))
                        bash_code_state = bash_code
                    else:
                        bash_code_state = bash_code
                    # then update code so code tab is active
                    await ws.send(json.dumps({
                        "type": "code_update",
                        "filename": "question.sh",
                        "content": bash_code,
                    }))
                    # finally, update terminal
                    result = run_command(bash_code, "bash")
                    await ws.send(json.dumps({
                        "type": "terminal_output",
                        "lines": [
                            { "stream": "stdin",  "text": f"bash question.sh {args}" },
                            { "stream": "stdout", "text": result.stdout },
                        ]
                    }))
            elif conv_id.startswith("supervisor"):
                mode = "super"
                message_body, super_messages = send_message(user_message, super_messages, mode, student_messages)
            if message_body != "":
                await ws.send(
                    json.dumps(
                        {
                            "type": "chat_message",
                            "conv_id": conv_id,
                            "sender": "Student",
                            "content": message_body,
                        }
                    )
                )
            


def send_message(content: str, messages: list[dict[str, str]], mode: str, other_messages=None):
    if mode == "student":
        context = STUDENT_CONTEXT
        kwargs = {"output_config": STUDENT_CONFIG}
    elif mode == "super":
        context = SUPER_CONTEXT.format(other_messages)
        kwargs = {}
    messages.append({"role": "user", "content": content})
    response = CLIENT.messages.create(
        model="claude-haiku-4-5",
        max_tokens=1024,
        system=context,
        messages=messages,
        **kwargs
    )
    role = response.role
    reply_body = response.content[0].text
    messages.append({"role": role, "content": reply_body})
    return reply_body, messages


def run_command(script: str, language: str):
    logging.info(f"Running script: {script}")
    with tempfile.NamedTemporaryFile('w', dir=".", delete=False) as f:
        f.write(script)
    if script[:2] == "#!":
        command = [f.name]
    else:
        command = [language, f.name]
    
    result = subprocess.run(command, text=True, stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
    logging.info(f"Ran command: {command}")
    logging.info(f"Result object {result}")
    logging.info(f"output was:\n{result.stdout}")
    # os.unlink(f.name)

    return result

async def main():
    async with websockets.serve(handler, "localhost", 8765):
        await asyncio.Future()  # run forever

asyncio.run(main())
