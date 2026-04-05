"""
ZeroType — Step 2: Fine-tune Qwen2.5 3B with LoRA via Oumi
============================================================

CONCEPTS EXPLAINED:
──────────────────
• Base model: Qwen2.5-3B-Instruct — already knows language, math, reasoning.
  We just need to steer it toward student task JSON output.

• LoRA (Low-Rank Adaptation):
  Instead of updating ALL 3 billion weights (expensive), LoRA inserts tiny
  "adapter" matrices into the model. Only those adapters get trained.
  Result: fine-tuning in minutes on a laptop instead of days on a GPU cluster.

• JSONL format: one training example per line, each a JSON object with
  "input" and "output" keys.

• Prompt template: wraps every input in the same format the model expects,
  so it learns to respond consistently.

HOW TO RUN:
──────────
1. pip install oumi transformers torch peft accelerate bitsandbytes
2. python generate_data.py         # creates train.jsonl, val.jsonl
3. python finetune_oumi.py         # trains the model, saves to ./zerotype-model/
"""

# ── Option A: Oumi config-based fine-tuning (recommended) ──────────────────
# Save this as zerotype_oumi_config.yaml and run:
#   oumi train -c zerotype_oumi_config.yaml

OUMI_CONFIG_YAML = """
# zerotype_oumi_config.yaml
model:
  model_name: "Qwen/Qwen2.5-3B-Instruct"   # Downloaded from HuggingFace automatically
  torch_dtype: "bfloat16"                    # Use bfloat16 to save memory

training:
  output_dir: "./zerotype-model"
  num_train_epochs: 3                        # 3 passes over your data
  per_device_train_batch_size: 2             # 2 examples at once (low = less RAM)
  gradient_accumulation_steps: 4            # Simulate batch of 8
  learning_rate: 2e-4                        # Standard LoRA learning rate
  warmup_ratio: 0.03
  logging_steps: 10
  save_steps: 50
  evaluation_strategy: "steps"
  eval_steps: 50
  load_best_model_at_end: true

peft:                                        # PEFT = Parameter-Efficient Fine-Tuning
  peft_type: "LORA"
  r: 16                                      # LoRA rank — how many adapter params
  lora_alpha: 32                             # Scaling factor (usually 2x rank)
  target_modules: ["q_proj", "v_proj"]      # Which layers to adapt (attention)
  lora_dropout: 0.05
  bias: "none"

data:
  train:
    dataset_name: "json"
    dataset_path: "./train.jsonl"
  validation:
    dataset_name: "json"
    dataset_path: "./val.jsonl"
  preprocessing:
    prompt_template: |
      <|im_start|>system
      You are ZeroType, a student voice assistant. Extract intent from voice commands
      and output ONLY valid JSON. No explanation. No extra text. JSON only.
      <|im_end|>
      <|im_start|>user
      {input}
      <|im_end|>
      <|im_start|>assistant
      {output}
      <|im_end|>
"""

# ── Option B: Pure Python fine-tuning (if Oumi isn't available) ─────────────
# This uses HuggingFace TRL + PEFT directly — same result, more code.

PYTHON_FINETUNE_CODE = '''
from transformers import AutoTokenizer, AutoModelForCausalLM, TrainingArguments
from peft import LoraConfig, get_peft_model, TaskType
from trl import SFTTrainer
from datasets import load_dataset
import torch

MODEL_NAME = "Qwen/Qwen2.5-3B-Instruct"

# 1. Load tokenizer and model
print("Loading model... (this downloads ~6GB first time)")
tokenizer = AutoTokenizer.from_pretrained(MODEL_NAME, trust_remote_code=True)
model = AutoModelForCausalLM.from_pretrained(
    MODEL_NAME,
    torch_dtype=torch.bfloat16,     # Half precision to save RAM
    device_map="auto",               # Use GPU if available, else CPU
    trust_remote_code=True
)

# 2. Apply LoRA — only adapt attention layers
lora_config = LoraConfig(
    task_type=TaskType.CAUSAL_LM,
    r=16,                            # Rank of the LoRA matrices
    lora_alpha=32,                   # Scale factor
    target_modules=["q_proj", "v_proj"],  # Attention query & value projections
    lora_dropout=0.05,
    bias="none"
)
model = get_peft_model(model, lora_config)
model.print_trainable_parameters()
# Expected output: trainable params: ~4M || all params: 3B || trainable%: ~0.13%
# That's the magic of LoRA — only 0.13% of weights get trained!

# 3. Load data
PROMPT_TEMPLATE = """<|im_start|>system
You are ZeroType. Extract intent from voice commands. Output ONLY valid JSON.
<|im_end|>
<|im_start|>user
{input}
<|im_end|>
<|im_start|>assistant
{output}
<|im_end|>"""

def format_example(example):
    return {"text": PROMPT_TEMPLATE.format(
        input=example["input"],
        output=example["output"]
    )}

dataset = load_dataset("json", data_files={
    "train": "train.jsonl",
    "validation": "val.jsonl"
})
dataset = dataset.map(format_example)

# 4. Training config
training_args = TrainingArguments(
    output_dir="./zerotype-model",
    num_train_epochs=3,
    per_device_train_batch_size=2,
    gradient_accumulation_steps=4,
    learning_rate=2e-4,
    bf16=True,
    logging_steps=10,
    save_strategy="epoch",
    evaluation_strategy="epoch",
    report_to="none"                 # Disable wandb
)

# 5. Train
trainer = SFTTrainer(
    model=model,
    args=training_args,
    train_dataset=dataset["train"],
    eval_dataset=dataset["validation"],
    dataset_text_field="text",
    max_seq_length=512,
)

print("Starting fine-tuning...")
trainer.train()

# 6. Save the LoRA adapter (NOT the full model — just the 4MB of changed weights)
model.save_pretrained("./zerotype-adapter")
tokenizer.save_pretrained("./zerotype-adapter")
print("✅ Adapter saved to ./zerotype-adapter/")
'''

# Write the YAML config
with open("zerotype_oumi_config.yaml", "w") as f:
    f.write(OUMI_CONFIG_YAML.strip())

# Write the Python fallback
with open("finetune_python.py", "w") as f:
    f.write(PYTHON_FINETUNE_CODE.strip())

print("✅ Files created:")
print("  zerotype_oumi_config.yaml  → run with: oumi train -c zerotype_oumi_config.yaml")
print("  finetune_python.py         → run with: python finetune_python.py")
print()
print("💡 What happens during training:")
print("  - Model reads each (input, output) pair")
print("  - It predicts the output token by token")
print("  - Loss = how wrong it was")
print("  - Backprop updates ONLY the LoRA adapter weights")
print("  - After 3 epochs your model reliably outputs clean JSON")
