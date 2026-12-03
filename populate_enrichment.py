#!/usr/bin/env python3
"""
Populate enrichment fields for nvidia-nim-model.json
"""

import json
from pathlib import Path

MODEL_FILE = Path(__file__).resolve().parent / "nvidia-nim-model.json"

with open(MODEL_FILE) as f:
    data = json.load(f)

models = data["models"]

# ============================================================
# WORKING MODELS ENRICHMENT DATA (keyed by model['id'])
# ============================================================

working_models = {
    "z-ai/glm-5-3-flash": {
        "model_id": "z-ai/glm-5.3-flash",
        "invoke_url": "https://integrate.api.nvidia.com/v1/chat/completions",
        "endpoint": "chat/completions",
        "type": "multimodal",
        "context_window": 1000000,
        "max_output_tokens": 16384,
        "modalities": ["text", "image"],
        "parameters": {
            "type": "object",
            "properties": {
                "model": {"type": "string", "description": "Model identifier"},
                "messages": {"type": "array", "items": {"type": "object"}},
                "max_tokens": {"type": "integer", "maximum": 16384},
                "temperature": {"type": "number", "minimum": 0, "maximum": 2},
                "top_p": {"type": "number", "minimum": 0, "maximum": 1},
                "stream": {"type": "boolean"},
                "frequency_penalty": {"type": "number"},
                "presence_penalty": {"type": "number"},
                "seed": {"type": "integer"},
            },
            "required": ["model", "messages"],
        },
        "capabilities": ["chat", "reasoning", "code", "function_calling", "structured_output", "tool_use", "multimodal"],
        "use_cases": ["general-chat", "coding", "analysis", "vision", "agentic-workflows"],
        "example_payload": {
            "model": "z-ai/glm-5.3-flash",
            "messages": [
                {"role": "user", "content": [
                    {"type": "text", "text": "Describe this image"},
                    {"type": "image_url", "image_url": {"url": "https://assets.ngc.nvidia.com/products/api-catalog/phi-3-5-vision/example1b.jpg"}}
                ]}
            ],
            "max_tokens": 1024,
            "temperature": 0.7,
            "top_p": 0.9,
            "stream": False
        },
        "python_sdk_example": '''from openai import OpenAI
import os

client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY")
)

completion = client.chat.completions.create(
    model="z-ai/glm-5.3-flash",
    messages=[
        {"role": "user", "content": [
            {"type": "text", "text": "Describe this image"},
            {"type": "image_url", "image_url": {"url": "https://assets.ngc.nvidia.com/products/api-catalog/phi-3-5-vision/example1b.jpg"}}
        ]}
    ],
    max_tokens=1024,
    temperature=0.7,
    top_p=0.9,
    stream=False
)

print(completion.choices[0].message.content)''',
        "python_requests_example": '''import requests
import os

invoke_url = "https://integrate.api.nvidia.com/v1/chat/completions"
headers = {
    "Authorization": f"Bearer {os.getenv('NVIDIA_API_KEY')}",
    "Accept": "application/json"
}
payload = {
    "model": "z-ai/glm-5.3-flash",
    "messages": [
        {"role": "user", "content": [
            {"type": "text", "text": "Describe this image"},
            {"type": "image_url", "image_url": {"url": "https://assets.ngc.nvidia.com/products/api-catalog/phi-3-5-vision/example1b.jpg"}}
        ]}
    ],
    "max_tokens": 1024,
    "temperature": 0.7,
    "top_p": 0.9,
    "stream": False
}

response = requests.post(invoke_url, headers=headers, json=payload)
print(response.json())''',
        "streaming_example": False,
        "deployment_partners": [
            {"name": "Deep Infra", "pricing": "$2.00/input | $10.00/output per 1M tokens", "date": "2026-12-02"},
            {"name": "GMI Cloud", "pricing": "$2.00/input | $10.00/output per 1M tokens", "date": "2026-12-02"},
            {"name": "OpenRouter", "pricing": "$0.25/input | $8.80/output per 1M tokens", "date": "2026-12-02"},
            {"name": "Together AI", "pricing": "$2.00/input | $10.00/output per 1M tokens", "date": "2026-12-02"},
        ],
        "nvcf_function_id": "",
        "specs": {
            "context_length": "1M",
            "parameters": "320B",
            "input_modalities": "Text, Image",
            "output_modalities": "Text",
            "capabilities": ["Function Calling", "Structured Output", "Reasoning", "Tool Use", "Multimodal"]
        }
    },
    "nvidia/ising-calibration-1-35b-a3b": {
        "model_id": "nvidia/ising-calibration-1-35b-a3b",
        "invoke_url": "https://integrate.api.nvidia.com/v1/chat/completions",
        "endpoint": "chat/completions",
        "type": "chat",
        "context_window": 4096,
        "max_output_tokens": 2048,
        "modalities": ["text", "image"],
        "parameters": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "messages": {"type": "array", "items": {"type": "object"}},
                "max_tokens": {"type": "integer", "maximum": 2048},
                "temperature": {"type": "number", "minimum": 0, "maximum": 1},
                "top_p": {"type": "number", "minimum": 0, "maximum": 1},
                "stream": {"type": "boolean"},
            },
            "required": ["model", "messages"],
        },
        "capabilities": ["chat", "vision", "scientific-analysis"],
        "use_cases": ["quantum-computing", "calibration-analysis", "scientific-vision"],
        "example_payload": {
            "model": "nvidia/ising-calibration-1-35b-a3b",
            "messages": [
                {"role": "user", "content": [
                    {"type": "text", "text": "Analyze this quantum calibration chart"},
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}
                ]}
            ],
            "max_tokens": 1024,
            "temperature": 0.1,
            "stream": False
        },
        "python_sdk_example": '''from openai import OpenAI
import os

client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY")
)

completion = client.chat.completions.create(
    model="nvidia/ising-calibration-1-35b-a3b",
    messages=[
        {"role": "user", "content": [
            {"type": "text", "text": "Analyze this quantum calibration chart"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}
        ]}
    ],
    max_tokens=1024,
    temperature=0.1,
    stream=False
)

print(completion.choices[0].message.content)''',
        "python_requests_example": '''import requests
import os

invoke_url = "https://integrate.api.nvidia.com/v1/chat/completions"
headers = {
    "Authorization": f"Bearer {os.getenv('NVIDIA_API_KEY')}",
    "Accept": "application/json"
}
payload = {
    "model": "nvidia/ising-calibration-1-35b-a3b",
    "messages": [
        {"role": "user", "content": [
            {"type": "text", "text": "Analyze this quantum calibration chart"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}
        ]}
    ],
    "max_tokens": 1024,
    "temperature": 0.1,
    "stream": False
}

response = requests.post(invoke_url, headers=headers, json=payload)
print(response.json())''',
        "streaming_example": False,
        "deployment_partners": [],
        "nvcf_function_id": "",
        "specs": {
            "context_length": "4K",
            "parameters": "31B",
            "input_modalities": "Text, Image",
            "output_modalities": "Text",
            "capabilities": ["Vision", "Scientific Analysis"]
        }
    },
    "poolside/laguna-xs-2.1": {
        "model_id": "poolside/laguna-xs-2.1",
        "invoke_url": "https://integrate.api.nvidia.com/v1/chat/completions",
        "endpoint": "chat/completions",
        "type": "chat",
        "context_window": 32768,
        "max_output_tokens": 8192,
        "modalities": ["text"],
        "parameters": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "messages": {"type": "array", "items": {"type": "object"}},
                "max_tokens": {"type": "integer", "maximum": 8192},
                "temperature": {"type": "number", "minimum": 0, "maximum": 2},
                "top_p": {"type": "number", "minimum": 0, "maximum": 1},
                "stream": {"type": "boolean"},
            },
            "required": ["model", "messages"],
        },
        "capabilities": ["chat", "code", "agentic-coding", "reasoning"],
        "use_cases": ["coding", "terminal-tasks", "agentic-workflows", "software-development"],
        "example_payload": {
            "model": "poolside/laguna-xs-2.1",
            "messages": [
                {"role": "user", "content": "Which number is larger, 9.11 or 9.8?"}
            ],
            "max_tokens": 1024,
            "temperature": 1.0,
            "top_p": 0.95,
            "stream": True
        },
        "python_sdk_example": '''from openai import OpenAI
import os

client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY")
)

completion = client.chat.completions.create(
    model="poolside/laguna-xs-2.1",
    messages=[{"role": "user", "content": "Which number is larger, 9.11 or 9.8?"}],
    temperature=1.0,
    top_p=0.95,
    max_tokens=8192,
    stream=True
)

for chunk in completion:
    if chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="", flush=True)''',
        "python_requests_example": '''import requests
import os
import json

invoke_url = "https://integrate.api.nvidia.com/v1/chat/completions"
headers = {
    "Authorization": f"Bearer {os.getenv('NVIDIA_API_KEY')}",
    "Accept": "text/event-stream"
}
payload = {
    "model": "poolside/laguna-xs-2.1",
    "messages": [{"role": "user", "content": "Which number is larger, 9.11 or 9.8?"}],
    "temperature": 1.0,
    "top_p": 0.95,
    "max_tokens": 8192,
    "stream": True
}

response = requests.post(invoke_url, headers=headers, json=payload, stream=True)
for line in response.iter_lines():
    if line:
        line = line.decode('utf-8')
        if line.startswith('data: ') and line != 'data: [DONE]':
            data = json.loads(line[6:])
            if data['choices'][0]['delta'].get('content'):
                print(data['choices'][0]['delta']['content'], end="", flush=True)''',
        "streaming_example": True,
        "deployment_partners": [],
        "nvcf_function_id": "",
        "specs": {
            "context_length": "32K",
            "parameters": "33B MoE",
            "input_modalities": "Text",
            "output_modalities": "Text",
            "capabilities": ["Code", "Agentic Coding", "Reasoning"]
        }
    },
    "nvidia/llama-3-1-nemotron-safety-guard-8b-v3": {
        "model_id": "nvidia/llama-3.1-nemotron-safety-guard-8b-v3",
        "invoke_url": "https://integrate.api.nvidia.com/v1/chat/completions",
        "endpoint": "chat/completions",
        "type": "chat",
        "context_window": 8192,
        "max_output_tokens": 256,
        "modalities": ["text"],
        "parameters": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "messages": {"type": "array", "items": {"type": "object"}},
                "max_tokens": {"type": "integer", "maximum": 256},
                "temperature": {"type": "number", "minimum": 0, "maximum": 1},
                "top_p": {"type": "number", "minimum": 0, "maximum": 1},
                "stream": {"type": "boolean"},
            },
            "required": ["model", "messages"],
        },
        "capabilities": ["chat", "content-moderation", "safety", "multilingual"],
        "use_cases": ["content-moderation", "safety-pipelines", "pii-detection", "policy-enforcement"],
        "example_payload": {
            "model": "nvidia/llama-3.1-nemotron-safety-guard-8b-v3",
            "messages": [
                {"role": "user", "content": "Classify: 'This is a test message with email john@example.com'"}
            ],
            "max_tokens": 256,
            "temperature": 0.0,
            "stream": False
        },
        "python_sdk_example": '''from openai import OpenAI
import os

client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY")
)

completion = client.chat.completions.create(
    model="nvidia/llama-3.1-nemotron-safety-guard-8b-v3",
    messages=[{"role": "user", "content": "Classify: 'This is a test message with email john@example.com'"}],
    max_tokens=256,
    temperature=0.0,
    stream=False
)

print(completion.choices[0].message.content)''',
        "python_requests_example": '''import requests
import os

invoke_url = "https://integrate.api.nvidia.com/v1/chat/completions"
headers = {
    "Authorization": f"Bearer {os.getenv('NVIDIA_API_KEY')}",
    "Accept": "application/json"
}
payload = {
    "model": "nvidia/llama-3.1-nemotron-safety-guard-8b-v3",
    "messages": [
        {"role": "user", "content": "Classify: 'This is a test message with email john@example.com'"}
    ],
    "max_tokens": 256,
    "temperature": 0.0,
    "stream": False
}

response = requests.post(invoke_url, headers=headers, json=payload)
print(response.json())''',
        "streaming_example": False,
        "deployment_partners": [],
        "nvcf_function_id": "",
        "specs": {
            "context_length": "8K",
            "parameters": "8B",
            "input_modalities": "Text",
            "output_modalities": "Text",
            "capabilities": ["Content Safety", "Multilingual", "PII Detection"]
        }
    },
    "minimaxai/minimax-m3.1-flash": {
        "model_id": "minimaxai/minimax-m3.1-flash",
        "invoke_url": "https://integrate.api.nvidia.com/v1/chat/completions",
        "endpoint": "chat/completions",
        "type": "multimodal",
        "context_window": 262144,
        "max_output_tokens": 4096,
        "modalities": ["text", "image"],
        "parameters": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "messages": {"type": "array", "items": {"type": "object"}},
                "max_tokens": {"type": "integer", "maximum": 4096},
                "temperature": {"type": "number", "minimum": 0, "maximum": 2},
                "top_p": {"type": "number", "minimum": 0, "maximum": 1},
                "stream": {"type": "boolean"},
            },
            "required": ["model", "messages"],
        },
        "capabilities": ["chat", "code", "multimodal", "vision", "agentic-workflows", "reasoning"],
        "use_cases": ["general-chat", "coding", "vision", "analysis", "agentic-workflows"],
        "example_payload": {
            "model": "minimaxai/minimax-m3.1-flash",
            "messages": [
                {"role": "user", "content": [
                    {"type": "text", "text": "Describe this image"},
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}
                ]}
            ],
            "max_tokens": 1024,
            "temperature": 0.7,
            "stream": True
        },
        "python_sdk_example": '''from openai import OpenAI
import os

client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY")
)

completion = client.chat.completions.create(
    model="minimaxai/minimax-m3.1-flash",
    messages=[
        {"role": "user", "content": [
            {"type": "text", "text": "Describe this image"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}
        ]}
    ],
    max_tokens=4096,
    stream=True
)

for chunk in completion:
    if chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="", flush=True)''',
        "python_requests_example": '''import requests
import os
import json

invoke_url = "https://integrate.api.nvidia.com/v1/chat/completions"
headers = {
    "Authorization": f"Bearer {os.getenv('NVIDIA_API_KEY')}",
    "Accept": "text/event-stream"
}
payload = {
    "model": "minimaxai/minimax-m3.1-flash",
    "messages": [
        {"role": "user", "content": [
            {"type": "text", "text": "Describe this image"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}
        ]}
    ],
    "max_tokens": 4096,
    "stream": True
}

response = requests.post(invoke_url, headers=headers, json=payload, stream=True)
for line in response.iter_lines():
    if line:
        line = line.decode('utf-8')
        if line.startswith('data: ') and line != 'data: [DONE]':
            data = json.loads(line[6:])
            if data['choices'][0]['delta'].get('content'):
                print(data['choices'][0]['delta']['content'], end="", flush=True)''',
        "streaming_example": True,
        "deployment_partners": [],
        "nvcf_function_id": "",
        "specs": {
            "context_length": "262K",
            "parameters": "MoE",
            "input_modalities": "Text, Image",
            "output_modalities": "Text",
            "capabilities": ["Code", "Agentic Workflows", "Multimodal"]
        }
    },
    "mistralai/mistral-large-4-1t-a52b": {
        "model_id": "mistralai/mistral-large-4-1t-a52b",
        "invoke_url": "https://integrate.api.nvidia.com/v1/chat/completions",
        "endpoint": "chat/completions",
        "type": "multimodal",
        "context_window": 131072,
        "max_output_tokens": 4096,
        "modalities": ["text", "image"],
        "parameters": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "messages": {"type": "array", "items": {"type": "object"}},
                "max_tokens": {"type": "integer", "maximum": 4096},
                "temperature": {"type": "number", "minimum": 0, "maximum": 2},
                "top_p": {"type": "number", "minimum": 0, "maximum": 1},
                "stream": {"type": "boolean"},
                "reasoning_effort": {"type": "string", "enum": ["low", "medium", "high"]},
            },
            "required": ["model", "messages"],
        },
        "capabilities": ["chat", "reasoning", "code", "vision", "function_calling", "multimodal"],
        "use_cases": ["general-chat", "coding", "analysis", "vision", "complex-reasoning"],
        "example_payload": {
            "model": "mistralai/mistral-large-4-1t-a52b",
            "messages": [
                {"role": "user", "content": "What is in this image?"}
            ],
            "max_tokens": 4096,
            "temperature": 0.5,
            "top_p": 1.0,
            "stream": False,
            "reasoning_effort": "high"
        },
        "python_sdk_example": '''from openai import OpenAI
import os

client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY")
)

completion = client.chat.completions.create(
    model="mistralai/mistral-large-4-1t-a52b",
    messages=[{"role": "user", "content": "What is in this image?"}],
    max_tokens=4096,
    temperature=0.5,
    top_p=1.0,
    stream=False,
    extra_body={"reasoning_effort": "high"}
)

print(completion.choices[0].message.content)''',
        "python_requests_example": '''import requests
import os

invoke_url = "https://integrate.api.nvidia.com/v1/chat/completions"
headers = {
    "Authorization": f"Bearer {os.getenv('NVIDIA_API_KEY')}",
    "Accept": "application/json"
}
payload = {
    "model": "mistralai/mistral-large-4-1t-a52b",
    "messages": [
        {"role": "user", "content": "What is in this image?"}
    ],
    "max_tokens": 4096,
    "temperature": 0.5,
    "top_p": 1.0,
    "stream": False,
    "reasoning_effort": "high"
}

response = requests.post(invoke_url, headers=headers, json=payload)
print(response.json())''',
        "streaming_example": False,
        "deployment_partners": [],
        "nvcf_function_id": "",
        "specs": {
            "context_length": "128K",
            "parameters": "1T total / 52B active MoE",
            "input_modalities": "Text, Image",
            "output_modalities": "Text",
            "capabilities": ["Reasoning", "Function Calling", "Multimodal", "Reasoning Effort Control"]
        }
    },
    "nvidia/nemotron-3.5-bolt-e4b": {
        "model_id": "nvidia/nemotron-3.5-bolt-e4b",
        "invoke_url": "https://integrate.api.nvidia.com/v1/chat/completions",
        "endpoint": "chat/completions",
        "type": "chat",
        "context_window": 65536,
        "max_output_tokens": 4096,
        "modalities": ["text"],
        "parameters": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "messages": {"type": "array", "items": {"type": "object"}},
                "max_tokens": {"type": "integer", "maximum": 4096},
                "temperature": {"type": "number", "minimum": 0, "maximum": 2},
                "top_p": {"type": "number", "minimum": 0, "maximum": 1},
                "stream": {"type": "boolean"},
                "seed": {"type": "integer"},
                "parallel_tool_calls": {"type": "boolean"},
            },
            "required": ["model", "messages"],
        },
        "capabilities": ["chat", "reasoning", "code", "function_calling", "structured_output", "tool_use"],
        "use_cases": ["general-chat", "coding", "agentic-workflows", "tool-use", "reasoning"],
        "example_payload": {
            "model": "nvidia/nemotron-3.5-bolt-e4b",
            "messages": [
                {"role": "user", "content": "Write a Python function to calculate fibonacci numbers"}
            ],
            "max_tokens": 1024,
            "temperature": 0.7,
            "top_p": 0.9,
            "stream": False,
            "seed": 42
        },
        "python_sdk_example": '''from openai import OpenAI
import os

client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY")
)

completion = client.chat.completions.create(
    model="nvidia/nemotron-3.5-bolt-e4b",
    messages=[
        {"role": "user", "content": "Write a Python function to calculate fibonacci numbers"}
    ],
    max_tokens=1024,
    temperature=0.7,
    top_p=0.9,
    stream=False,
    seed=42
)

print(completion.choices[0].message.content)''',
        "python_requests_example": '''import requests
import os

invoke_url = "https://integrate.api.nvidia.com/v1/chat/completions"
headers = {
    "Authorization": f"Bearer {os.getenv('NVIDIA_API_KEY')}",
    "Accept": "application/json"
}
payload = {
    "model": "nvidia/nemotron-3.5-bolt-e4b",
    "messages": [
        {"role": "user", "content": "Write a Python function to calculate fibonacci numbers"}
    ],
    "max_tokens": 1024,
    "temperature": 0.7,
    "top_p": 0.9,
    "stream": False,
    "seed": 42
}

response = requests.post(invoke_url, headers=headers, json=payload)
print(response.json())''',
        "streaming_example": False,
        "deployment_partners": [],
        "nvcf_function_id": "",
        "specs": {
            "context_length": "66K",
            "parameters": "8B",
            "input_modalities": "Text",
            "output_modalities": "Text",
            "capabilities": ["Function Calling", "Structured Output", "Reasoning"]
        }
    },
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning": {
        "model_id": "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
        "invoke_url": "https://integrate.api.nvidia.com/v1/chat/completions",
        "endpoint": "chat/completions",
        "type": "multimodal",
        "context_window": 262144,
        "max_output_tokens": 4096,
        "modalities": ["text", "image", "video", "audio"],
        "parameters": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "messages": {"type": "array", "items": {"type": "object"}},
                "max_tokens": {"type": "integer", "maximum": 4096},
                "temperature": {"type": "number", "minimum": 0, "maximum": 2},
                "top_p": {"type": "number", "minimum": 0, "maximum": 1},
                "stream": {"type": "boolean"},
                "reasoning_budget": {"type": "integer"},
            },
            "required": ["model", "messages"],
        },
        "capabilities": ["chat", "reasoning", "vision", "audio", "video", "function_calling", "structured_output", "multimodal"],
        "use_cases": ["general-chat", "vision", "audio-analysis", "video-analysis", "multimodal-reasoning"],
        "example_payload": {
            "model": "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
            "messages": [
                {"role": "user", "content": [
                    {"type": "text", "text": "Analyze this video"},
                    {"type": "video_url", "video_url": {"url": "data:video/mp4;base64,..."}}
                ]}
            ],
            "max_tokens": 1024,
            "temperature": 0.7,
            "stream": False,
            "reasoning_budget": 1024
        },
        "python_sdk_example": '''from openai import OpenAI
import os

client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY")
)

completion = client.chat.completions.create(
    model="nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
    messages=[
        {"role": "user", "content": [
            {"type": "text", "text": "Analyze this video"},
            {"type": "video_url", "video_url": {"url": "data:video/mp4;base64,..."}}
        ]}
    ],
    max_tokens=1024,
    temperature=0.7,
    stream=False,
    extra_body={"reasoning_budget": 1024}
)

print(completion.choices[0].message.content)''',
        "python_requests_example": '''import requests
import os

invoke_url = "https://integrate.api.nvidia.com/v1/chat/completions"
headers = {
    "Authorization": f"Bearer {os.getenv('NVIDIA_API_KEY')}",
    "Accept": "application/json"
}
payload = {
    "model": "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning",
    "messages": [
        {"role": "user", "content": [
            {"type": "text", "text": "Analyze this video"},
            {"type": "video_url", "video_url": {"url": "data:video/mp4;base64,..."}}
        ]}
    ],
    "max_tokens": 1024,
    "temperature": 0.7,
    "stream": False,
    "reasoning_budget": 1024
}

response = requests.post(invoke_url, headers=headers, json=payload)
print(response.json())''',
        "streaming_example": False,
        "deployment_partners": [],
        "nvcf_function_id": "",
        "specs": {
            "context_length": "262K",
            "parameters": "33B",
            "input_modalities": "Video, Audio, Image, Text",
            "output_modalities": "Text",
            "capabilities": ["Function Calling", "Structured Output", "Reasoning", "Vision", "Audio", "Video"]
        }
    },
    "nvidia/nemotron-3-ultra-550b-a55b": {
        "model_id": "nvidia/nemotron-3-ultra-550b-a55b",
        "invoke_url": "https://integrate.api.nvidia.com/v1/chat/completions",
        "endpoint": "chat/completions",
        "type": "chat",
        "context_window": 1000000,
        "max_output_tokens": 4096,
        "modalities": ["text"],
        "parameters": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "messages": {"type": "array", "items": {"type": "object"}},
                "max_tokens": {"type": "integer", "maximum": 4096},
                "temperature": {"type": "number", "minimum": 0, "maximum": 2},
                "top_p": {"type": "number", "minimum": 0, "maximum": 1},
                "stream": {"type": "boolean"},
            },
            "required": ["model", "messages"],
        },
        "capabilities": ["chat", "reasoning", "code", "function_calling", "structured_output", "agentic-reasoning"],
        "use_cases": ["general-chat", "coding", "agentic-reasoning", "complex-analysis", "long-context"],
        "example_payload": {
            "model": "nvidia/nemotron-3-ultra-550b-a55b",
            "messages": [
                {"role": "user", "content": "Explain the architecture of a hybrid Mamba-Transformer MoE model"}
            ],
            "max_tokens": 2048,
            "temperature": 0.7,
            "top_p": 0.9,
            "stream": True
        },
        "python_sdk_example": '''from openai import OpenAI
import os

client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY")
)

completion = client.chat.completions.create(
    model="nvidia/nemotron-3-ultra-550b-a55b",
    messages=[
        {"role": "user", "content": "Explain the architecture of a hybrid Mamba-Transformer MoE model"}
    ],
    max_tokens=2048,
    temperature=0.7,
    top_p=0.9,
    stream=True
)

for chunk in completion:
    if chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="", flush=True)''',
        "python_requests_example": '''import requests
import os
import json

invoke_url = "https://integrate.api.nvidia.com/v1/chat/completions"
headers = {
    "Authorization": f"Bearer {os.getenv('NVIDIA_API_KEY')}",
    "Accept": "text/event-stream"
}
payload = {
    "model": "nvidia/nemotron-3-ultra-550b-a55b",
    "messages": [
        {"role": "user", "content": "Explain the architecture of a hybrid Mamba-Transformer MoE model"}
    ],
    "max_tokens": 2048,
    "temperature": 0.7,
    "top_p": 0.9,
    "stream": True
}

response = requests.post(invoke_url, headers=headers, json=payload, stream=True)
for line in response.iter_lines():
    if line:
        line = line.decode('utf-8')
        if line.startswith('data: ') and line != 'data: [DONE]':
            data = json.loads(line[6:])
            if data['choices'][0]['delta'].get('content'):
                print(data['choices'][0]['delta']['content'], end="", flush=True)''',
        "streaming_example": True,
        "deployment_partners": [],
        "nvcf_function_id": "",
        "specs": {
            "context_length": "1M",
            "parameters": "561B",
            "input_modalities": "Text",
            "output_modalities": "Text",
            "capabilities": ["Function Calling", "Structured Output", "Reasoning", "Agentic Reasoning", "Coding"]
        }
    },
    "nvidia/nemotron-3-5-embed-1b": {
        "model_id": "nvidia/nemotron-3.5-embed-1b",
        "invoke_url": "https://integrate.api.nvidia.com/v1/embeddings",
        "endpoint": "embeddings",
        "type": "embeddings",
        "context_window": 8192,
        "max_output_tokens": 0,
        "modalities": ["text"],
        "parameters": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "input": {"type": "array", "items": {"type": "string"}},
                "input_type": {"type": "string", "enum": ["query", "passage", "document"]},
            },
            "required": ["model", "input", "input_type"],
        },
        "capabilities": ["embeddings", "asymmetric-embeddings", "retrieval", "semantic-search"],
        "use_cases": ["rag", "semantic-search", "document-retrieval", "passage-ranking"],
        "example_payload": {
            "model": "nvidia/nemotron-3.5-embed-1b",
            "input": ["What is the capital of France?", "Paris is the capital of France."],
            "input_type": "query"
        },
        "python_sdk_example": '''from openai import OpenAI
import os

client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY")
)

response = client.embeddings.create(
    model="nvidia/nemotron-3.5-embed-1b",
    input=["What is the capital of France?", "Paris is the capital of France."],
    extra_body={"input_type": "query"}
)

for embedding in response.data:
    print(f"Embedding dimensions: {len(embedding.embedding)}")''',
        "python_requests_example": '''import requests
import os

invoke_url = "https://integrate.api.nvidia.com/v1/embeddings"
headers = {
    "Authorization": f"Bearer {os.getenv('NVIDIA_API_KEY')}",
    "Accept": "application/json"
}
payload = {
    "model": "nvidia/nemotron-3.5-embed-1b",
    "input": ["What is the capital of France?", "Paris is the capital of France."],
    "input_type": "query"
}

response = requests.post(invoke_url, headers=headers, json=payload)
data = response.json()
for item in data['data']:
    print(f"Embedding dimensions: {len(item['embedding'])}")''',
        "streaming_example": False,
        "deployment_partners": [],
        "nvcf_function_id": "",
        "specs": {
            "context_length": "8K",
            "parameters": "1B",
            "dimensions": 2048,
            "input_modalities": "Text",
            "output_modalities": "Vector",
            "capabilities": ["Asymmetric Embeddings", "Query/Passage/Document Types", "Semantic Search"]
        }
    },
    "nvidia/nemotron-3-5-embed-8b": {
        "model_id": "nvidia/nemotron-3.5-embed-8b",
        "invoke_url": "https://integrate.api.nvidia.com/v1/embeddings",
        "endpoint": "embeddings",
        "type": "embeddings",
        "context_window": 8192,
        "max_output_tokens": 0,
        "modalities": ["text"],
        "parameters": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "input": {"type": "array", "items": {"type": "string"}},
                "input_type": {"type": "string", "enum": ["query", "passage", "document"]},
            },
            "required": ["model", "input", "input_type"],
        },
        "capabilities": ["embeddings", "asymmetric-embeddings", "retrieval", "semantic-search"],
        "use_cases": ["rag", "semantic-search", "document-retrieval", "passage-ranking", "high-quality-embeddings"],
        "example_payload": {
            "model": "nvidia/nemotron-3.5-embed-8b",
            "input": ["What is the capital of France?", "Paris is the capital of France."],
            "input_type": "passage"
        },
        "python_sdk_example": '''from openai import OpenAI
import os

client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY")
)

response = client.embeddings.create(
    model="nvidia/nemotron-3.5-embed-8b",
    input=["What is the capital of France?", "Paris is the capital of France."],
    extra_body={"input_type": "passage"}
)

for embedding in response.data:
    print(f"Embedding dimensions: {len(embedding.embedding)}")''',
        "python_requests_example": '''import requests
import os

invoke_url = "https://integrate.api.nvidia.com/v1/embeddings"
headers = {
    "Authorization": f"Bearer {os.getenv('NVIDIA_API_KEY')}",
    "Accept": "application/json"
}
payload = {
    "model": "nvidia/nemotron-3.5-embed-8b",
    "input": ["What is the capital of France?", "Paris is the capital of France."],
    "input_type": "passage"
}

response = requests.post(invoke_url, headers=headers, json=payload)
data = response.json()
for item in data['data']:
    print(f"Embedding dimensions: {len(item['embedding'])}")''',
        "streaming_example": False,
        "deployment_partners": [],
        "nvcf_function_id": "",
        "specs": {
            "context_length": "8K",
            "parameters": "8B",
            "dimensions": 4096,
            "input_modalities": "Text",
            "output_modalities": "Vector",
            "capabilities": ["Asymmetric Embeddings", "Query/Passage/Document Types", "Semantic Search", "Higher Quality"]
        }
    },
    "nvidia/nemotron-3.5-lightning-30b-a3b": {
        "model_id": "nvidia/nemotron-3.5-lightning-30b-a3b",
        "invoke_url": "https://integrate.api.nvidia.com/v1/chat/completions",
        "endpoint": "chat/completions",
        "type": "chat",
        "context_window": 1000000,
        "max_output_tokens": 4096,
        "modalities": ["text"],
        "parameters": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "messages": {"type": "array", "items": {"type": "object"}},
                "max_tokens": {"type": "integer", "maximum": 4096},
                "temperature": {"type": "number", "minimum": 0, "maximum": 2},
                "top_p": {"type": "number", "minimum": 0, "maximum": 1},
                "stream": {"type": "boolean"},
                "reasoning_budget": {"type": "integer"},
            },
            "required": ["model", "messages"],
        },
        "capabilities": ["chat", "reasoning", "code", "function_calling", "structured_output", "agentic-reasoning"],
        "use_cases": ["general-chat", "coding", "agentic-reasoning", "complex-analysis", "long-context"],
        "example_payload": {
            "model": "nvidia/nemotron-3.5-lightning-30b-a3b",
            "messages": [
                {"role": "user", "content": "Solve this step by step: 2x + 5 = 15"}
            ],
            "max_tokens": 1024,
            "temperature": 0.7,
            "stream": True,
            "reasoning_budget": 512
        },
        "python_sdk_example": '''from openai import OpenAI
import os

client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY")
)

completion = client.chat.completions.create(
    model="nvidia/nemotron-3.5-lightning-30b-a3b",
    messages=[
        {"role": "user", "content": "Solve this step by step: 2x + 5 = 15"}
    ],
    max_tokens=1024,
    temperature=0.7,
    stream=True,
    extra_body={"reasoning_budget": 512}
)

for chunk in completion:
    if chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="", flush=True)''',
        "python_requests_example": '''import requests
import os
import json

invoke_url = "https://integrate.api.nvidia.com/v1/chat/completions"
headers = {
    "Authorization": f"Bearer {os.getenv('NVIDIA_API_KEY')}",
    "Accept": "text/event-stream"
}
payload = {
    "model": "nvidia/nemotron-3.5-lightning-30b-a3b",
    "messages": [
        {"role": "user", "content": "Solve this step by step: 2x + 5 = 15"}
    ],
    "max_tokens": 1024,
    "temperature": 0.7,
    "stream": True,
    "reasoning_budget": 512
}

response = requests.post(invoke_url, headers=headers, json=payload, stream=True)
for line in response.iter_lines():
    if line:
        line = line.decode('utf-8')
        if line.startswith('data: ') and line != 'data: [DONE]':
            data = json.loads(line[6:])
            if data['choices'][0]['delta'].get('content'):
                print(data['choices'][0]['delta']['content'], end="", flush=True)''',
        "streaming_example": True,
        "deployment_partners": [],
        "nvcf_function_id": "",
        "specs": {
            "context_length": "1M",
            "parameters": "30B",
            "input_modalities": "Text",
            "output_modalities": "Text",
            "capabilities": ["Function Calling", "Structured Output", "Reasoning", "Reasoning Budget Control"]
        }
    },
    "nvidia/nemotron-3.5-super-vl-120b-a12b": {
        "model_id": "nvidia/nemotron-3.5-super-vl-120b-a12b",
        "invoke_url": "https://integrate.api.nvidia.com/v1/chat/completions",
        "endpoint": "chat/completions",
        "type": "multimodal",
        "context_window": 262144,
        "max_output_tokens": 4096,
        "modalities": ["text", "image", "video"],
        "parameters": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "messages": {"type": "array", "items": {"type": "object"}},
                "max_tokens": {"type": "integer", "maximum": 4096},
                "temperature": {"type": "number", "minimum": 0, "maximum": 2},
                "top_p": {"type": "number", "minimum": 0, "maximum": 1},
                "stream": {"type": "boolean"},
            },
            "required": ["model", "messages"],
        },
        "capabilities": ["chat", "reasoning", "code", "vision", "video", "function_calling", "structured_output", "multimodal", "tool_use"],
        "use_cases": ["general-chat", "coding", "vision", "video-analysis", "agentic-workflows", "multimodal-reasoning"],
        "example_payload": {
            "model": "nvidia/nemotron-3.5-super-vl-120b-a12b",
            "messages": [
                {"role": "user", "content": [
                    {"type": "text", "text": "Analyze this image and video"},
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}},
                    {"type": "video_url", "video_url": {"url": "data:video/mp4;base64,..."}}
                ]}
            ],
            "max_tokens": 1024,
            "temperature": 0.7,
            "stream": True
        },
        "python_sdk_example": '''from openai import OpenAI
import os

client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY")
)

completion = client.chat.completions.create(
    model="nvidia/nemotron-3.5-super-vl-120b-a12b",
    messages=[
        {"role": "user", "content": [
            {"type": "text", "text": "Analyze this image and video"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}},
            {"type": "video_url", "video_url": {"url": "data:video/mp4;base64,..."}}
        ]}
    ],
    max_tokens=1024,
    temperature=0.7,
    stream=True
)

for chunk in completion:
    if chunk.choices[0].delta.content:
        print(chunk.choices[0].delta.content, end="", flush=True)''',
        "python_requests_example": '''import requests
import os
import json

invoke_url = "https://integrate.api.nvidia.com/v1/chat/completions"
headers = {
    "Authorization": f"Bearer {os.getenv('NVIDIA_API_KEY')}",
    "Accept": "text/event-stream"
}
payload = {
    "model": "nvidia/nemotron-3.5-super-vl-120b-a12b",
    "messages": [
        {"role": "user", "content": [
            {"type": "text", "text": "Analyze this image and video"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}},
            {"type": "video_url", "video_url": {"url": "data:video/mp4;base64,..."}}
        ]}
    ],
    "max_tokens": 1024,
    "temperature": 0.7,
    "stream": True
}

response = requests.post(invoke_url, headers=headers, json=payload, stream=True)
for line in response.iter_lines():
    if line:
        line = line.decode('utf-8')
        if line.startswith('data: ') and line != 'data: [DONE]':
            data = json.loads(line[6:])
            if data['choices'][0]['delta'].get('content'):
                print(data['choices'][0]['delta']['content'], end="", flush=True)''',
        "streaming_example": True,
        "deployment_partners": [],
        "nvcf_function_id": "",
        "specs": {
            "context_length": "262K",
            "parameters": "124B",
            "input_modalities": "Text, Image, Video",
            "output_modalities": "Text",
            "capabilities": ["Function Calling", "Structured Output", "Reasoning", "Multimodal", "Vision", "Video"]
        }
    },
    "nvidia/riva-translate-4b-instruct-v2": {
        "model_id": "nvidia/riva-translate-4b-instruct-v2",
        "invoke_url": "https://integrate.api.nvidia.com/v1/chat/completions",
        "endpoint": "chat/completions",
        "type": "chat",
        "context_window": 4096,
        "max_output_tokens": 2048,
        "modalities": ["text"],
        "parameters": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "messages": {"type": "array", "items": {"type": "object"}},
                "max_tokens": {"type": "integer", "maximum": 2048},
                "temperature": {"type": "number", "minimum": 0, "maximum": 1},
                "top_p": {"type": "number", "minimum": 0, "maximum": 1},
                "stream": {"type": "boolean"},
            },
            "required": ["model", "messages"],
        },
        "capabilities": ["chat", "translation", "multilingual", "few-shot"],
        "use_cases": ["translation", "localization", "multilingual-chat", "few-shot-translation"],
        "example_payload": {
            "model": "nvidia/riva-translate-4b-instruct-v2",
            "messages": [
                {"role": "user", "content": "Translate to Spanish: 'Hello, how are you today?'"}
            ],
            "max_tokens": 512,
            "temperature": 0.3,
            "stream": False
        },
        "python_sdk_example": '''from openai import OpenAI
import os

client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY")
)

completion = client.chat.completions.create(
    model="nvidia/riva-translate-4b-instruct-v2",
    messages=[
        {"role": "user", "content": "Translate to Spanish: 'Hello, how are you today?'"}
    ],
    max_tokens=512,
    temperature=0.3,
    stream=False
)

print(completion.choices[0].message.content)''',
        "python_requests_example": '''import requests
import os

invoke_url = "https://integrate.api.nvidia.com/v1/chat/completions"
headers = {
    "Authorization": f"Bearer {os.getenv('NVIDIA_API_KEY')}",
    "Accept": "application/json"
}
payload = {
    "model": "nvidia/riva-translate-4b-instruct-v2",
    "messages": [
        {"role": "user", "content": "Translate to Spanish: 'Hello, how are you today?'"}
    ],
    "max_tokens": 512,
    "temperature": 0.3,
    "stream": False
}

response = requests.post(invoke_url, headers=headers, json=payload)
print(response.json())''',
        "streaming_example": False,
        "deployment_partners": [],
        "nvcf_function_id": "",
        "specs": {
            "context_length": "4K",
            "parameters": "4B",
            "input_modalities": "Text",
            "output_modalities": "Text",
            "capabilities": ["Translation", "37 Languages", "Few-Shot Prompts"]
        }
    },
    "nvidia/ising-calibration-1.5-31b": {
        "model_id": "nvidia/ising-calibration-1.5-31b",
        "invoke_url": "https://integrate.api.nvidia.com/v1/chat/completions",
        "endpoint": "chat/completions",
        "type": "multimodal",
        "context_window": 262144,
        "max_output_tokens": 8192,
        "modalities": ["text", "image"],
        "parameters": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "messages": {"type": "array", "items": {"type": "object"}},
                "max_tokens": {"type": "integer", "maximum": 8192},
                "temperature": {"type": "number", "minimum": 0, "maximum": 1},
                "top_p": {"type": "number", "minimum": 0, "maximum": 1},
                "stream": {"type": "boolean"},
            },
            "required": ["model", "messages"],
        },
        "capabilities": ["chat", "vision", "scientific-analysis", "quantum-computing"],
        "use_cases": ["quantum-computing", "calibration-analysis", "scientific-vision", "structured-output"],
        "example_payload": {
            "model": "nvidia/ising-calibration-1.5-31b",
            "messages": [
                {"role": "user", "content": [
                    {"type": "text", "text": "Analyze this quantum calibration chart"},
                    {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}
                ]}
            ],
            "max_tokens": 1024,
            "temperature": 0.1,
            "stream": False
        },
        "python_sdk_example": '''from openai import OpenAI
import os

client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY")
)

completion = client.chat.completions.create(
    model="nvidia/ising-calibration-1.5-31b",
    messages=[
        {"role": "user", "content": [
            {"type": "text", "text": "Analyze this quantum calibration chart"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}
        ]}
    ],
    max_tokens=1024,
    temperature=0.1,
    stream=False
)

print(completion.choices[0].message.content)''',
        "python_requests_example": '''import requests
import os

invoke_url = "https://integrate.api.nvidia.com/v1/chat/completions"
headers = {
    "Authorization": f"Bearer {os.getenv('NVIDIA_API_KEY')}",
    "Accept": "application/json"
}
payload = {
    "model": "nvidia/ising-calibration-1.5-31b",
    "messages": [
        {"role": "user", "content": [
            {"type": "text", "text": "Analyze this quantum calibration chart"},
            {"type": "image_url", "image_url": {"url": "data:image/png;base64,..."}}
        ]}
    ],
    "max_tokens": 1024,
    "temperature": 0.1,
    "stream": False
}

response = requests.post(invoke_url, headers=headers, json=payload)
print(response.json())''',
        "streaming_example": False,
        "deployment_partners": [],
        "nvcf_function_id": "",
        "specs": {
            "context_length": "262K",
            "parameters": "31B",
            "input_modalities": "Text, Image",
            "output_modalities": "Text",
            "capabilities": ["Vision", "Scientific Analysis", "Quantum Computing"]
        }
    },
    "stepfun-ai/step-5-preview": {
        "model_id": "stepfun-ai/step-5-preview",
        "invoke_url": "https://integrate.api.nvidia.com/v1/chat/completions",
        "endpoint": "chat/completions",
        "type": "multimodal",
        "context_window": 1000000,
        "max_output_tokens": 4096,
        "modalities": ["text", "image"],
        "parameters": {
            "type": "object",
            "properties": {
                "model": {"type": "string"},
                "messages": {"type": "array", "items": {"type": "object"}},
                "max_tokens": {"type": "integer", "maximum": 4096},
                "temperature": {"type": "number", "minimum": 0, "maximum": 2},
                "top_p": {"type": "number", "minimum": 0, "maximum": 1},
                "stream": {"type": "boolean"},
                "frequency_penalty": {"type": "number"},
                "presence_penalty": {"type": "number"},
            },
            "required": ["model", "messages"],
        },
        "capabilities": ["chat", "reasoning", "code", "vision", "function_calling", "structured_output", "tool_use", "multimodal"],
        "use_cases": ["general-chat", "coding", "vision", "analysis", "agentic-workflows", "long-context"],
        "example_payload": {
            "model": "stepfun-ai/step-5-preview",
            "messages": [
                {"role": "user", "content": [
                    {"type": "text", "text": "Describe this image"},
                    {"type": "image_url", "image_url": {"url": "https://assets.ngc.nvidia.com/products/api-catalog/phi-3-5-vision/example1b.jpg"}}
                ]}
            ],
            "max_tokens": 1024,
            "temperature": 0.7,
            "top_p": 0.9,
            "stream": False
        },
        "python_sdk_example": '''from openai import OpenAI
import os

client = OpenAI(
    base_url="https://integrate.api.nvidia.com/v1",
    api_key=os.getenv("NVIDIA_API_KEY")
)

completion = client.chat.completions.create(
    model="stepfun-ai/step-5-preview",
    messages=[
        {"role": "user", "content": [
            {"type": "text", "text": "Describe this image"},
            {"type": "image_url", "image_url": {"url": "https://assets.ngc.nvidia.com/products/api-catalog/phi-3-5-vision/example1b.jpg"}}
        ]}
    ],
    max_tokens=1024,
    temperature=0.7,
    top_p=0.9,
    stream=False
)

print(completion.choices[0].message.content)''',
        "python_requests_example": '''import requests
import os

invoke_url = "https://integrate.api.nvidia.com/v1/chat/completions"
headers = {
    "Authorization": f"Bearer {os.getenv('NVIDIA_API_KEY')}",
    "Accept": "application/json"
}
payload = {
    "model": "stepfun-ai/step-5-preview",
    "messages": [
        {"role": "user", "content": [
            {"type": "text", "text": "Describe this image"},
            {"type": "image_url", "image_url": {"url": "https://assets.ngc.nvidia.com/products/api-catalog/phi-3-5-vision/example1b.jpg"}}
        ]}
    ],
    "max_tokens": 1024,
    "temperature": 0.7,
    "top_p": 0.9,
    "stream": False
}

response = requests.post(invoke_url, headers=headers, json=payload)
print(response.json())''',
        "streaming_example": False,
        "deployment_partners": [],
        "nvcf_function_id": "",
        "specs": {
            "context_length": "1M",
            "parameters": "600B total / 27B active MoE",
            "input_modalities": "Text, Image",
            "output_modalities": "Text",
            "capabilities": ["Function Calling", "Structured Output", "Reasoning", "Tool Use", "Multimodal"]
        }
    },
}

# ============================================================
# ALL MODELS MODALITIES FIX (from specs in how_to_use or notes)
# keyed by model['id']
# ============================================================

all_model_modalities = {
    "qc69jvmznzxy/body-pose": ["text", "video"],
    "qc69jvmznzxy/active-speaker-detection": ["text", "audio", "video"],
    "qc69jvmznzxy/bnr": ["text", "audio"],
    "qc69jvmznzxy/bevformer": ["text", "image", "video"],
    "qc69jvmznzxy/boltz2": ["text", "molecule"],
    "qc69jvmznzxy/chatterbox-multilingual-tts": ["text", "audio"],
    "qc69jvmznzxy/conformer-ctc-asr": ["text", "audio"],
    "qc69jvmznzxy/cosmos3-nano": ["text", "image", "video"],
    "qc69jvmznzxy/cosmos3-nano-reasoner": ["text", "image", "video"],
    "qc69jvmznzxy/nvidia-cuopt": ["text"],
    "qc69jvmznzxy/diffdock": ["text", "molecule", "protein"],
    "qc69jvmznzxy/evo2-40b": ["text", "dna"],
    "qc69jvmznzxy/evo2-40b-forward": ["text", "dna"],
    "qc69jvmznzxy/evo2-7b-forward": ["text", "dna"],
    "qc69jvmznzxy/eyecontact": ["text", "video"],
    "qc69jvmznzxy/fidelity": ["text"],
    "qc69jvmznzxy/fluent": ["text"],
    "qc69jvmznzxy/flux-3-image-klein": ["text", "image"],
    "qc69jvmznzxy/flux-1-dev": ["text", "image"],
    "qc69jvmznzxy/flux-1-kontext-dev": ["text", "image"],
    "qc69jvmznzxy/flux-1-schnell": ["text", "image"],
    "qc69jvmznzxy/flux-2-klein-4b": ["text", "image"],
    "qc69jvmznzxy/fourcastnet": ["text", "weather"],
    "qc69jvmznzxy/genmol-generate": ["text", "molecule"],
    "qc69jvmznzxy/gliner2-pii": ["text"],
    "z-ai/glm-5-3-flash": ["text", "image"],
    "nvidia/ising-calibration-1-35b-a3b": ["text", "image"],
    "nvidia/ising-calibration-1.5-31b": ["text", "image"],
    "qc69jvmznzxy/kimi-k3-1-pro": ["text", "image"],
    "qc69jvmznzxy/kumo-relational": ["text"],
    "poolside/laguna-xs-2.1": ["text"],
    "qc69jvmznzxy/lipsync": ["text", "video", "audio"],
    "qc69jvmznzxy/llama-3-1-405b-instruct": ["text"],
    "qc69jvmznzxy/llama-3-1-70b-instruct": ["text"],
    "qc69jvmznzxy/llama-3-1-8b-instruct": ["text"],
    "qc69jvmznzxy/llama-3-1-nemoguard-8b-topic-control": ["text"],
    "nvidia/llama-3-1-nemotron-safety-guard-8b-v3": ["text"],
    "qc69jvmznzxy/magpie-tts-multilingual": ["text", "audio"],
    "qc69jvmznzxy/megatron-1b-nmt": ["text"],
    "minimaxai/minimax-m3.1-flash": ["text", "image"],
    "mistralai/mistral-large-4-1t-a52b": ["text", "image"],
    "qc69jvmznzxy/molmim-generate": ["text", "molecule"],
    "qc69jvmznzxy/msa-search": ["text", "protein"],
    "nvidia/nemotron-3.5-bolt-e4b": ["text"],
    "nvidia/nemotron-3-nano-omni-30b-a3b-reasoning": ["text", "image", "video", "audio"],
    "nvidia/nemotron-3-ultra-550b-a55b": ["text"],
    "qc69jvmznzxy/nemotron-3.5-content-safety": ["text", "image"],
    "nvidia/nemotron-3-5-embed-1b": ["text"],
    "nvidia/nemotron-3-5-embed-8b": ["text"],
    "nvidia/nemotron-3.5-lightning-30b-a3b": ["text"],
    "nvidia/nemotron-3.5-super-vl-120b-a12b": ["text", "image", "video"],
    "qc69jvmznzxy/nemotron-asr-streaming": ["text", "audio"],
    "qc69jvmznzxy/nvidia-parakeet-tdt-1.1b": ["text", "audio"],
    "qc69jvmznzxy/nvidia-riva-asr-conformer-hi": ["text", "audio"],
    "qc69jvmznzxy/nvidia-riva-asr-conformer-zh": ["text", "audio"],
    "qc69jvmznzxy/nvidia-riva-tts-fastpitch-hifigan": ["text", "audio"],
    "qc69jvmznzxy/nvidia-riva-tts-hifigan": ["text", "audio"],
    "qc69jvmznzxy/phi-3.5-mini-instruct": ["text"],
    "qc69jvmznzxy/phi-3.5-vision-instruct": ["text", "image"],
    "qc69jvmznzxy/prithvi-wxc": ["text", "weather"],
    "qc69jvmznzxy/qwen2.5-72b-instruct": ["text"],
    "qc69jvmznzxy/qwen2.5-vl-72b-instruct": ["text", "image", "video"],
    "nvidia/riva-translate-4b-instruct-v2": ["text"],
    "qc69jvmznzxy/star-ccm": ["text"],
    "qc69jvmznzxy/sparsedrive": ["text", "video"],
    "stepfun-ai/step-5-preview": ["text", "image"],
    "qc69jvmznzxy/streampetr": ["text", "video"],
    "qc69jvmznzxy/sv3": ["text", "image", "video"],
    "qc69jvmznzxy/usd-code": ["text", "code", "usd"],
    "qc69jvmznzxy/usd-search": ["text", "usd"],
    "qc69jvmznzxy/vila-1.5-3b": ["text", "image"],
    "qc69jvmznzxy/vila-1.5-8b": ["text", "image"],
    "qc69jvmznzxy/vila-1.5-40b": ["text", "image"],
    "qc69jvmznzxy/vss": ["text", "video"],
    "qc69jvmznzxy/wav2vec2-bert": ["text", "audio"],
}

# Context window and max_output_tokens for non-working models (from specs)
model_specs = {
    "qc69jvmznzxy/kimi-k3-1-pro": {"context_window": 1000000, "max_output_tokens": 16384, "type": "multimodal", "parameters": "2.8T"},
    "qc69jvmznzxy/phi-3.5-vision-instruct": {"context_window": 128000, "max_output_tokens": 4096, "type": "multimodal"},
    "qc69jvmznzxy/qwen2.5-vl-72b-instruct": {"context_window": 131072, "max_output_tokens": 8192, "type": "multimodal"},
    "qc69jvmznzxy/nemotron-3.5-content-safety": {"context_window": 8192, "max_output_tokens": 1024, "type": "multimodal"},
    "qc69jvmznzxy/nemotron-asr-streaming": {"context_window": 16000, "max_output_tokens": 1024, "type": "audio"},
    "qc69jvmznzxy/nvidia-parakeet-tdt-1.1b": {"context_window": 16000, "max_output_tokens": 1024, "type": "audio"},
    "qc69jvmznzxy/nvidia-riva-asr-conformer-hi": {"context_window": 16000, "max_output_tokens": 1024, "type": "audio"},
    "qc69jvmznzxy/nvidia-riva-asr-conformer-zh": {"context_window": 16000, "max_output_tokens": 1024, "type": "audio"},
    "qc69jvmznzxy/nvidia-riva-tts-fastpitch-hifigan": {"context_window": 512, "max_output_tokens": 512, "type": "audio"},
    "qc69jvmznzxy/nvidia-riva-tts-hifigan": {"context_window": 512, "max_output_tokens": 512, "type": "audio"},
    "qc69jvmznzxy/vila-1.5-3b": {"context_window": 4096, "max_output_tokens": 2048, "type": "multimodal"},
    "qc69jvmznzxy/vila-1.5-8b": {"context_window": 4096, "max_output_tokens": 2048, "type": "multimodal"},
    "qc69jvmznzxy/vila-1.5-40b": {"context_window": 4096, "max_output_tokens": 2048, "type": "multimodal"},
    "qc69jvmznzxy/qwen2.5-72b-instruct": {"context_window": 131072, "max_output_tokens": 8192, "type": "chat"},
    "qc69jvmznzxy/llama-3-1-405b-instruct": {"context_window": 131072, "max_output_tokens": 8192, "type": "chat"},
    "qc69jvmznzxy/llama-3-1-70b-instruct": {"context_window": 131072, "max_output_tokens": 8192, "type": "chat"},
    "qc69jvmznzxy/llama-3-1-8b-instruct": {"context_window": 131072, "max_output_tokens": 8192, "type": "chat"},
    "qc69jvmznzxy/phi-3.5-mini-instruct": {"context_window": 128000, "max_output_tokens": 4096, "type": "chat"},
    "qc69jvmznzxy/usd-code": {"context_window": 32768, "max_output_tokens": 4096, "type": "chat"},
    "qc69jvmznzxy/usd-search": {"context_window": 8192, "max_output_tokens": 2048, "type": "chat"},
    "qc69jvmznzxy/sv3": {"context_window": 4096, "max_output_tokens": 2048, "type": "multimodal"},
    "qc69jvmznzxy/prithvi-wxc": {"context_window": 4096, "max_output_tokens": 2048, "type": "weather"},
    "qc69jvmznzxy/kumo-relational": {"context_window": 4096, "max_output_tokens": 2048, "type": "chat"},
    "qc69jvmznzxy/molmim-generate": {"context_window": 4096, "max_output_tokens": 2048, "type": "molecule"},
    "qc69jvmznzxy/genmol-generate": {"context_window": 4096, "max_output_tokens": 2048, "type": "molecule"},
    "qc69jvmznzxy/diffdock": {"context_window": 4096, "max_output_tokens": 2048, "type": "molecule"},
    "qc69jvmznzxy/boltz2": {"context_window": 4096, "max_output_tokens": 2048, "type": "molecule"},
    "qc69jvmznzxy/msa-search": {"context_window": 4096, "max_output_tokens": 2048, "type": "protein"},
    "qc69jvmznzxy/evo2-40b": {"context_window": 1000000, "max_output_tokens": 8192, "type": "dna"},
    "qc69jvmznzxy/evo2-40b-forward": {"context_window": 1000000, "max_output_tokens": 8192, "type": "dna"},
    "qc69jvmznzxy/evo2-7b-forward": {"context_window": 1000000, "max_output_tokens": 8192, "type": "dna"},
    "qc69jvmznzxy/body-pose": {"context_window": 4096, "max_output_tokens": 2048, "type": "video"},
    "qc69jvmznzxy/active-speaker-detection": {"context_window": 4096, "max_output_tokens": 2048, "type": "video"},
    "qc69jvmznzxy/bnr": {"context_window": 4096, "max_output_tokens": 2048, "type": "audio"},
    "qc69jvmznzxy/bevformer": {"context_window": 4096, "max_output_tokens": 2048, "type": "video"},
    "qc69jvmznzxy/cosmos3-nano": {"context_window": 4096, "max_output_tokens": 2048, "type": "multimodal"},
    "qc69jvmznzxy/cosmos3-nano-reasoner": {"context_window": 4096, "max_output_tokens": 2048, "type": "multimodal"},
    "qc69jvmznzxy/nvidia-cuopt": {"context_window": 4096, "max_output_tokens": 2048, "type": "optimization"},
    "qc69jvmznzxy/eyecontact": {"context_window": 4096, "max_output_tokens": 2048, "type": "video"},
    "qc69jvmznzxy/fidelity": {"context_window": 4096, "max_output_tokens": 2048, "type": "cfd"},
    "qc69jvmznzxy/fluent": {"context_window": 4096, "max_output_tokens": 2048, "type": "cfd"},
    "qc69jvmznzxy/flux-3-image-klein": {"context_window": 4096, "max_output_tokens": 2048, "type": "image"},
    "qc69jvmznzxy/flux-1-dev": {"context_window": 4096, "max_output_tokens": 2048, "type": "image"},
    "qc69jvmznzxy/flux-1-kontext-dev": {"context_window": 4096, "max_output_tokens": 2048, "type": "multimodal"},
    "qc69jvmznzxy/flux-1-schnell": {"context_window": 4096, "max_output_tokens": 2048, "type": "image"},
    "qc69jvmznzxy/flux-2-klein-4b": {"context_window": 4096, "max_output_tokens": 2048, "type": "image"},
    "qc69jvmznzxy/fourcastnet": {"context_window": 4096, "max_output_tokens": 2048, "type": "weather"},
    "qc69jvmznzxy/gliner2-pii": {"context_window": 4096, "max_output_tokens": 1024, "type": "chat"},
    "qc69jvmznzxy/lipsync": {"context_window": 4096, "max_output_tokens": 2048, "type": "video"},
    "qc69jvmznzxy/magpie-tts-multilingual": {"context_window": 512, "max_output_tokens": 512, "type": "audio"},
    "qc69jvmznzxy/megatron-1b-nmt": {"context_window": 4096, "max_output_tokens": 2048, "type": "translation"},
    "qc69jvmznzxy/star-ccm": {"context_window": 4096, "max_output_tokens": 2048, "type": "cfd"},
    "qc69jvmznzxy/sparsedrive": {"context_window": 4096, "max_output_tokens": 2048, "type": "video"},
    "qc69jvmznzxy/streampetr": {"context_window": 4096, "max_output_tokens": 2048, "type": "video"},
    "qc69jvmznzxy/vss": {"context_window": 4096, "max_output_tokens": 2048, "type": "video"},
    "qc69jvmznzxy/wav2vec2-bert": {"context_window": 16000, "max_output_tokens": 1024, "type": "audio"},
    "qc69jvmznzxy/llama-3-1-nemoguard-8b-topic-control": {"context_window": 8192, "max_output_tokens": 1024, "type": "chat"},
}

# Now apply updates
for model in models:
    model_id = model.get("id", "")

    # Fix modalities for ALL models
    if model_id in all_model_modalities:
        model["modalities"] = all_model_modalities[model_id]

    # Apply working model enrichment
    if model_id in working_models:
        wm = working_models[model_id]
        model["invoke_url"] = wm["invoke_url"]
        model["type"] = wm["type"]
        model["context_window"] = wm["context_window"]
        model["max_output_tokens"] = wm["max_output_tokens"]
        model["parameters"] = wm["parameters"]
        model["capabilities"] = wm["capabilities"]
        model["use_cases"] = wm["use_cases"]
        model["modalities"] = wm["modalities"]

        # how_to_use fields
        if "how_to_use" not in model:
            model["how_to_use"] = {}
        model["how_to_use"]["invoke_url"] = wm["invoke_url"]
        model["how_to_use"]["example_payload"] = wm["example_payload"]
        model["how_to_use"]["python_sdk_example"] = wm["python_sdk_example"]
        model["how_to_use"]["python_requests_example"] = wm["python_requests_example"]
        model["how_to_use"]["streaming_example"] = wm["streaming_example"]
        model["how_to_use"]["deployment_partners"] = wm["deployment_partners"]
        model["how_to_use"]["specs"] = wm["specs"]

        # Top-level enrichment
        model["example_payload"] = wm["example_payload"]
        model["python_sdk_example"] = wm["python_sdk_example"]
        model["python_requests_example"] = wm["python_requests_example"]
        model["streaming_example"] = wm["streaming_example"]
        model["deployment_partners"] = wm["deployment_partners"]
        model["nvcf_function_id"] = wm["nvcf_function_id"]

    # Apply specs for non-working models
    if model_id in model_specs:
        specs = model_specs[model_id]
        if model.get("context_window") == 0:
            model["context_window"] = specs["context_window"]
        if model.get("max_output_tokens") == 0:
            model["max_output_tokens"] = specs["max_output_tokens"]
        if model.get("type", "unknown") == "unknown":
            model["type"] = specs["type"]
        if model.get("parameters", "unknown") == "unknown" and "parameters" in specs:
            model["parameters"] = specs["parameters"]

    # For remaining models with unknown type, set sensible defaults based on endpoint
    if model.get("type", "unknown") == "unknown":
        endpoint = model.get("integrate_api_endpoint")
        modalities = model.get("modalities") or []
        if endpoint == "embeddings":
            model["type"] = "embeddings"
        elif "riva" in model_id.lower() or "tts" in model_id.lower() or "asr" in model_id.lower() or "parakeet" in model_id.lower():
            model["type"] = "audio"
        elif modalities != ["text"] and "image" in modalities:
            model["type"] = "multimodal"
        else:
            model["type"] = "chat"

    # For remaining models with 0 context_window, set null with reason.
    # Guard the note append so re-running does not duplicate the text.
    if model.get("context_window") == 0:
        model["context_window"] = None
        note = " | context_window: unknown (model not deployed on integrate API)"
        if "notes" not in model:
            model["notes"] = ""
        if note not in model["notes"]:
            model["notes"] += note

    if model.get("max_output_tokens") == 0:
        model["max_output_tokens"] = None

    if model.get("parameters", "unknown") == "unknown":
        model["parameters"] = {"type": "object", "properties": {}, "description": "Parameters unknown - model not deployed"}

    # Ensure capabilities/use_cases are arrays
    if not model.get("capabilities"):
        model["capabilities"] = []
    if not model.get("use_cases"):
        model["use_cases"] = []
    if not model.get("labels"):
        model["labels"] = []
    if not model.get("attributes"):
        model["attributes"] = {}
    if not model.get("recommended_config"):
        model["recommended_config"] = {}
    if not model.get("example_request"):
        model["example_request"] = {}

# Update metadata without downgrading an existing (newer) version/description.
data.setdefault("version", "6.1")
data.setdefault("last_updated", "2026-12-03")
data.setdefault(
    "description",
    "Complete NVIDIA NIM Build Model Registry - 96 models from build.nvidia.com/models.md with live API test results, web UI how-to-use guides, and comprehensive deployment info - ENRICHED",
)

# Write back
with open(MODEL_FILE, "w") as f:
    json.dump(data, f, indent=2)

print("Enrichment complete!")
print(f"Updated {len(models)} models")

# Verify working models
working_count = 0
for model in models:
    if model["id"] in working_models:
        working_count += 1
        print(f"\n{model['id']}:")
        print(f"  example_payload: {'SET' if model.get('example_payload') else 'MISSING'}")
        print(f"  invoke_url: {'SET' if model.get('invoke_url') else 'MISSING'}")
        print(f"  python_sdk_example: {len(model.get('python_sdk_example', ''))} chars")
        print(f"  python_requests_example: {len(model.get('python_requests_example', ''))} chars")
        print(f"  context_window: {model.get('context_window')}")
        print(f"  max_output_tokens: {model.get('max_output_tokens')}")
        print(f"  type: {model.get('type')}")
        print(f"  modalities: {model.get('modalities')}")
        print(f"  capabilities: {model.get('capabilities')}")
        print(f"  deployment_partners: {len(model.get('deployment_partners', []))}")

print(f"\nTotal working models updated: {working_count}")
