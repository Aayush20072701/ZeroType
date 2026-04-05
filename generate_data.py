"""
ZeroType - Step 1: Generate Training Data
=========================================
Builds train.jsonl and val.jsonl for planner-specific fine-tuning.
"""

import json
import random


random.seed(42)


def make_entry(input_text: str, output_dict: dict) -> dict:
    return {
        "input": input_text.strip(),
        "output": json.dumps(output_dict, ensure_ascii=False),
    }


def title_case(text: str) -> str:
    return text[:1].upper() + text[1:] if text else text


add_task_seeds = [
    {"task": "Submit ML report", "deadline": "Friday 11 PM", "category": "academic"},
    {"task": "Submit OS assignment", "deadline": "tomorrow evening", "category": "academic"},
    {"task": "Complete lab report", "deadline": "Monday", "category": "academic"},
    {"task": "Prepare for mid sem", "deadline": "next Wednesday", "category": "academic"},
    {"task": "Team sync meeting", "deadline": "today 3 PM", "category": "schedule"},
    {"task": "Study for OS exam", "deadline": "Sunday 9 PM", "category": "academic"},
    {"task": "Buy groceries", "deadline": "this evening", "category": "personal"},
    {"task": "Sleep", "deadline": "tonight 11 PM", "category": "personal"},
    {"task": "Complete UI mockup", "deadline": "Thursday", "category": "academic"},
    {"task": "Call mom", "deadline": "6 PM", "category": "personal"},
    {"task": "Review pull requests", "deadline": "noon", "category": "academic"},
    {"task": "Quiz on data structures", "deadline": "next Tuesday", "category": "academic"},
    {"task": "Submit Python project", "deadline": "Friday midnight", "category": "academic"},
    {"task": "Meal prep", "deadline": "Sunday afternoon", "category": "personal"},
    {"task": "Revise notes for lecture", "deadline": "tomorrow", "category": "academic"},
    {"task": "Practice presentation", "deadline": "tomorrow 7 PM", "category": "academic"},
    {"task": "Pay mess fee", "deadline": "Saturday morning", "category": "personal"},
    {"task": "Join robotics club meeting", "deadline": "Wednesday 5 PM", "category": "schedule"},
    {"task": "Finish database mini project", "deadline": "next Monday 10 AM", "category": "academic"},
    {"task": "Book train tickets", "deadline": "tonight", "category": "personal"},
]

add_templates = [
    "Add task {task} by {deadline}",
    "Remind me to {task_lower} by {deadline}",
    "I need to {task_lower} by {deadline}",
    "Schedule {task_lower} for {deadline}",
    "Put {task_lower} on my planner for {deadline}",
]

view_filters = [
    ("today", [
        "What are my tasks for today?",
        "Show me what I have today",
        "What's on my schedule today?",
        "List today's tasks",
    ]),
    ("tomorrow", [
        "What are my tasks for tomorrow?",
        "Show me what I have tomorrow",
        "What is due tomorrow?",
        "List tomorrow's tasks",
    ]),
    ("this_week", [
        "What do I have due this week?",
        "Show me this week's tasks",
        "List everything due this week",
        "What's left this week?",
    ]),
    ("all", [
        "Show me everything I have pending",
        "List all my tasks",
        "What do I still need to do?",
        "Show all pending tasks",
    ]),
    ("academic", [
        "List all academic tasks",
        "Show me my academic deadlines",
        "What academic work is pending?",
        "Show only my study tasks",
    ]),
    ("urgent", [
        "Show me urgent tasks",
        "What needs attention first?",
        "List urgent deadlines",
        "What is due soon?",
    ]),
]

complete_targets = [
    "Submit ML report",
    "lab report",
    "OS assignment",
    "Team sync meeting",
    "quiz preparation",
    "meal prep",
    "presentation practice",
    "database mini project",
]

complete_templates = [
    "Mark complete {task}",
    "Done with {task}",
    "I finished {task}",
    "Check off {task}",
]

delete_targets = [
    "Buy groceries",
    "Call mom",
    "study session Sunday",
    "mess fee reminder",
    "robotics club meeting",
]

delete_templates = [
    "Delete task {task}",
    "Remove {task}",
    "Cancel {task}",
    "Delete the reminder for {task}",
]

note_texts = [
    "Professor said exam will focus on chapter 5",
    "Bring laptop to lab tomorrow",
    "Project demo is in room 204",
    "Meet faculty mentor after class",
    "Carry charger for hackathon",
    "Submit fee receipt to office",
    "Remember to print poster by evening",
    "Team decided final color palette is green and gold",
]

note_templates = [
    "Quick note - {note}",
    "Note - {note}",
    "Add note {note}",
    "Save this note: {note}",
]

reminder_seeds = [
    ("Take attendance", "8 AM"),
    ("Class starting soon", "10 minutes before class"),
    ("Join the lab", "4 PM"),
    ("Call project teammate", "7 PM"),
    ("Leave for the venue", "tomorrow 6 AM"),
    ("Drink water", "every evening"),
]

reminder_templates = [
    "Remind me at {time} to {message_lower}",
    "Set a reminder for {time} to {message_lower}",
    "Create a reminder: {message} at {time}",
    "I need a reminder for {message_lower} at {time}",
]

morning_examples = [
    "Give me my morning briefing",
    "Morning briefing",
    "How does my day look this morning?",
    "What is my morning plan?",
]

suggestion_contexts = [
    (
        "Tasks: [Submit ML report - Friday 11PM URGENT], [Team sync - today 3PM], [Study OS - Monday 9PM]. What should I focus on?",
        "Submit ML report first because it is your nearest academic deadline.",
    ),
    (
        "Tasks: [Lab report - tomorrow 8AM URGENT], [Buy groceries - evening], [Call mom - 6PM]. What's next?",
        "Finish the lab report first because tomorrow morning is the tightest deadline.",
    ),
    (
        "Tasks: [Quiz on data structures - Tuesday], [Review notes - tomorrow], [Meal prep - Sunday]. Morning briefing.",
        "Good morning! Start by reviewing your notes so the quiz preparation feels lighter tomorrow.",
    ),
    (
        "Tasks: [Submit Python project - Friday midnight], [Team meeting - 2PM today], [OS assignment - Thursday]. What should I focus on?",
        "Attend the team meeting, then move straight into the Python project because the Friday deadline is close.",
    ),
    (
        "Tasks: [No urgent tasks]. What should I focus on?",
        "You are clear on urgent work, so this is the best time to get ahead on your next academic deadline.",
    ),
    (
        "Tasks: [5 tasks overdue], [Submit report - today 5PM]. Morning briefing.",
        "Good morning - clear the report due at 5PM first, then work through the overdue items one by one.",
    ),
    (
        "Tasks: [Hackathon PPT - Friday 4PM], [Poster print - Friday noon], [Club meeting - Friday 6PM]. What should I focus on next?",
        "Print the poster before noon, then move to the PPT because both are time-sensitive today.",
    ),
    (
        "Tasks: [Internship form - tonight], [DSA revision - tomorrow], [Laundry - Sunday]. What should I focus on?",
        "Finish the internship form first because it expires tonight and unlocks everything else.",
    ),
]


intent_examples = []

for seed in add_task_seeds:
    for template in add_templates:
        intent_examples.append(
            make_entry(
                template.format(task=seed["task"], task_lower=seed["task"].lower(), deadline=seed["deadline"]),
                {
                    "intent": "add_task",
                    "task": seed["task"],
                    "deadline": seed["deadline"],
                    "category": seed["category"],
                },
            )
        )

for filter_name, prompts in view_filters:
    for prompt in prompts:
        intent_examples.append(make_entry(prompt, {"intent": "view_tasks", "filter": filter_name}))

for task in complete_targets:
    for template in complete_templates:
        intent_examples.append(make_entry(template.format(task=task), {"intent": "mark_complete", "task": task}))

for task in delete_targets:
    for template in delete_templates:
        intent_examples.append(make_entry(template.format(task=task), {"intent": "delete_task", "task": task}))

for note in note_texts:
    for template in note_templates:
        intent_examples.append(make_entry(template.format(note=note), {"intent": "add_note", "note": note}))

for message, time_text in reminder_seeds:
    for template in reminder_templates:
        intent_examples.append(
            make_entry(
                template.format(message=message, message_lower=message.lower(), time=time_text),
                {"intent": "set_reminder", "message": message, "time": time_text},
            )
        )

for prompt in morning_examples:
    intent_examples.append(make_entry(prompt, {"intent": "morning_briefing"}))

suggestion_examples = [
    make_entry(prompt, {"intent": "suggest", "suggestion": suggestion})
    for prompt, suggestion in suggestion_contexts
]

all_examples = intent_examples + suggestion_examples
random.shuffle(all_examples)

split = int(len(all_examples) * 0.9)
train_data = all_examples[:split]
val_data = all_examples[split:]

with open("train.jsonl", "w", encoding="utf-8") as f:
    for item in train_data:
        f.write(json.dumps(item, ensure_ascii=False) + "\n")

with open("val.jsonl", "w", encoding="utf-8") as f:
    for item in val_data:
        f.write(json.dumps(item, ensure_ascii=False) + "\n")

print(f"Generated {len(train_data)} training examples")
print(f"Generated {len(val_data)} validation examples")
print("Files: train.jsonl, val.jsonl")
print("\nSample entry:")
print(json.dumps(train_data[0], indent=2, ensure_ascii=False))
