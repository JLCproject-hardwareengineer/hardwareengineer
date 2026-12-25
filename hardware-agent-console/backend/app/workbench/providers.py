"""Multi-provider LLM registry for the HardwareEngineer Workbench.

All providers use the user's own API key (stored locally, never returned in
full by the API).  Most speak the OpenAI chat-completions protocol; Claude is
reached through Anthropic's OpenAI-compatible endpoint.  Keys can also come
from environment variables so nothing has to be written to disk.
"""

from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path
from typing import Any

from . import catalog as cat

CONFIG_VERSION = 1

# id, display name, base URL, suggested models, env keys, notes
PROVIDERS: list[dict[str, Any]] = [
    {
        "id": "deepseek",
        "name": "DeepSeek",
        "name_zh": "DeepSeek",
        "featured": True,
        "category": "国内",
        "base_url": "https://api.deepseek.com/v1",
        "models": ["deepseek-chat", "deepseek-reasoner"],
        "env": ["WB_DEEPSEEK_API_KEY", "DEEPSEEK_API_KEY"],
        "key_hint": "sk-…",
        "docs": "https://platform.deepseek.com",
        "notes": "OpenAI 兼容；deepseek-chat 快，deepseek-reasoner 擅长推理。",
    },
    {
        "id": "mimo",
        "name": "Xiaomi MiMo",
        "name_zh": "小米 MiMo",
        "featured": True,
        "category": "国内",
        "base_url": "https://api.xiaomimimo.com/v1",
        "models": ["mimo-v2-flash"],
        "env": ["WB_MIMO_API_KEY", "MIMO_API_KEY"],
        "key_hint": "sk-…",
        "docs": "https://platform.xiaomimimo.com",
        "notes": "OpenAI 兼容；模型 ID 可在设置中自行修改。",
    },
    {
        "id": "doubao",
        "name": "Doubao (Volcano Ark)",
        "name_zh": "豆包（火山方舟）",
        "featured": True,
        "category": "国内",
        "base_url": "https://ark.cn-beijing.volces.com/api/v3",
        "models": ["doubao-seed-1-6-250615", "doubao-1-5-pro-32k-250115", "doubao-1-5-lite-32k-250115"],
        "env": ["WB_DOUBAO_API_KEY", "ARK_API_KEY", "DOUBAO_API_KEY"],
        "key_hint": "ARK API Key",
        "docs": "https://console.volcengine.com/ark",
        "notes": "火山方舟推理接入点 / 模型 ID 均可填写。",
    },
    {
        "id": "glm",
        "name": "Zhipu GLM",
        "name_zh": "智谱 GLM",
        "featured": True,
        "category": "国内",
        "base_url": "https://open.bigmodel.cn/api/paas/v4",
        "models": ["glm-4.6", "glm-4.5-air", "glm-4.5-flash"],
        "env": ["WB_GLM_API_KEY", "ZHIPUAI_API_KEY", "ZHIPU_API_KEY"],
        "key_hint": "id.secret",
        "docs": "https://open.bigmodel.cn",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "kimi",
        "name": "Kimi (Moonshot)",
        "name_zh": "Kimi（月之暗面）",
        "featured": True,
        "category": "国内",
        "base_url": "https://api.moonshot.cn/v1",
        "models": ["kimi-k2-0905-preview", "kimi-k2-turbo-preview", "moonshot-v1-32k"],
        "env": ["WB_KIMI_API_KEY", "MOONSHOT_API_KEY", "KIMI_API_KEY"],
        "key_hint": "sk-…",
        "docs": "https://platform.moonshot.cn",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "opencode",
        "name": "OpenCode Zen",
        "name_zh": "OpenCode（Zen）",
        "featured": True,
        "category": "聚合平台",
        "base_url": "https://opencode.ai/zen/v1",
        "models": ["grok-code", "qwen3-coder", "kimi-k2", "glm-4.6", "big-pickle"],
        "env": ["WB_OPENCODE_API_KEY", "OPENCODE_API_KEY"],
        "key_hint": "opencode key",
        "docs": "https://opencode.ai/docs/zen",
        "notes": "OpenCode 官方模型网关（OpenAI 兼容），模型 ID 可在设置中修改。",
    },
    {
        "id": "gemini",
        "name": "Google Gemini",
        "name_zh": "Google Gemini",
        "featured": True,
        "category": "国际",
        "base_url": "https://generativelanguage.googleapis.com/v1beta/openai",
        "models": ["gemini-2.5-pro", "gemini-2.5-flash", "gemini-2.5-flash-lite", "gemini-2.0-flash"],
        "env": ["WB_GEMINI_API_KEY", "GEMINI_API_KEY", "GOOGLE_API_KEY"],
        "key_hint": "AIza…",
        "docs": "https://ai.google.dev",
        "notes": "使用 Gemini 的 OpenAI 兼容端点。",
    },
    {
        "id": "openai",
        "name": "ChatGPT (OpenAI)",
        "name_zh": "ChatGPT（OpenAI）",
        "featured": True,
        "category": "国际",
        "base_url": "https://api.openai.com/v1",
        "models": ["gpt-5", "gpt-4.1", "gpt-4o", "o4-mini", "o3"],
        "env": ["WB_OPENAI_API_KEY", "OPENAI_API_KEY", "CHATGPT_API_KEY"],
        "key_hint": "sk-…",
        "docs": "https://platform.openai.com",
        "notes": "也支持自定义 base_url 指向兼容网关。",
    },
    {
        "id": "claude",
        "name": "Claude (Anthropic)",
        "name_zh": "Claude（Anthropic）",
        "featured": True,
        "category": "国际",
        "base_url": "https://api.anthropic.com/v1",
        "models": ["claude-sonnet-4-5", "claude-opus-4-1", "claude-haiku-4-5"],
        "env": ["WB_CLAUDE_API_KEY", "ANTHROPIC_API_KEY", "CLAUDE_API_KEY"],
        "key_hint": "sk-ant-…",
        "docs": "https://console.anthropic.com",
        "notes": "Anthropic 提供 OpenAI SDK 兼容端点 /v1。",
    },
    {
        "id": "grok",
        "name": "Grok (xAI)",
        "name_zh": "Grok（xAI）",
        "featured": True,
        "category": "国际",
        "base_url": "https://api.x.ai/v1",
        "models": ["grok-4", "grok-4-fast-reasoning", "grok-code-fast-1", "grok-3-mini"],
        "env": ["WB_GROK_API_KEY", "XAI_API_KEY", "GROK_API_KEY"],
        "key_hint": "xai-…",
        "docs": "https://console.x.ai",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "qwen",
        "name": "Qwen (DashScope)",
        "name_zh": "通义千问（百炼）",
        "featured": True,
        "category": "国内",
        "base_url": "https://dashscope.aliyuncs.com/compatible-mode/v1",
        "models": ["qwen3-coder-plus", "qwen-max", "qwen-plus", "qwen3-235b-a22b"],
        "env": ["WB_QWEN_API_KEY", "DASHSCOPE_API_KEY", "QWEN_API_KEY"],
        "key_hint": "sk-…",
        "docs": "https://bailian.console.aliyun.com",
        "notes": "阿里云百炼 OpenAI 兼容模式。",
    },
    {
        "id": "mistral",
        "name": "Mistral",
        "name_zh": "Mistral",
        "featured": True,
        "category": "国际",
        "base_url": "https://api.mistral.ai/v1",
        "models": ["mistral-large-latest", "magistral-medium-latest", "codestral-latest", "mistral-small-latest"],
        "env": ["WB_MISTRAL_API_KEY", "MISTRAL_API_KEY"],
        "key_hint": "…",
        "docs": "https://console.mistral.ai",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "huggingface",
        "name": "Hugging Face",
        "name_zh": "Hugging Face（Router）",
        "featured": True,
        "category": "聚合平台",
        "base_url": "https://router.huggingface.co/v1",
        "models": ["Qwen/Qwen3-Coder-480B-A35B-Instruct", "deepseek-ai/DeepSeek-V3.1", "meta-llama/Llama-3.3-70B-Instruct"],
        "env": ["WB_HUGGINGFACE_API_KEY", "HF_TOKEN", "HUGGINGFACE_API_KEY"],
        "key_hint": "hf_…",
        "docs": "https://huggingface.co/docs/inference-providers",
        "notes": "Hugging Face Inference Providers 的 OpenAI 兼容路由。",
    },
    {
        "id": "minimax",
        "name": "MiniMax",
        "name_zh": "MiniMax",
        "featured": True,
        "category": "国内",
        "base_url": "https://api.minimaxi.com/v1",
        "models": ["MiniMax-M2", "MiniMax-Text-01", "abab6.5s-chat"],
        "env": ["WB_MINIMAX_API_KEY", "MINIMAX_API_KEY"],
        "key_hint": "…",
        "docs": "https://platform.minimaxi.com",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "cohere",
        "name": "Cohere",
        "name_zh": "Cohere",
        "category": "国际",
        "base_url": "https://api.cohere.ai/compatibility/v1",
        "models": ["command-a-03-2025", "command-r-plus"],
        "env": ["WB_COHERE_API_KEY", "COHERE_API_KEY"],
        "key_hint": "…",
        "docs": "https://dashboard.cohere.com",
        "notes": "Compatibility API。",
    },
    {
        "id": "stepfun",
        "name": "StepFun",
        "name_zh": "阶跃星辰 StepFun",
        "category": "国内",
        "base_url": "https://api.stepfun.com/v1",
        "models": ["step-2-16k", "step-1v-8k"],
        "env": ["WB_STEPFUN_API_KEY", "STEPFUN_API_KEY"],
        "key_hint": "…",
        "docs": "https://platform.stepfun.com",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "baichuan",
        "name": "Baichuan",
        "name_zh": "百川智能",
        "category": "国内",
        "base_url": "https://api.baichuan-ai.com/v1",
        "models": ["Baichuan4", "Baichuan3-Turbo"],
        "env": ["WB_BAICHUAN_API_KEY", "BAICHUAN_API_KEY"],
        "key_hint": "…",
        "docs": "https://platform.baichuan-ai.com",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "hunyuan",
        "name": "Tencent Hunyuan",
        "name_zh": "腾讯混元",
        "category": "国内",
        "base_url": "https://api.hunyuan.cloud.tencent.com/v1",
        "models": ["hunyuan-turbos-latest", "hunyuan-t1-latest"],
        "env": ["WB_HUNYUAN_API_KEY", "HUNYUAN_API_KEY"],
        "key_hint": "…",
        "docs": "https://cloud.tencent.com/product/hunyuan",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "ernie",
        "name": "Baidu ERNIE",
        "name_zh": "百度文心",
        "category": "国内",
        "base_url": "https://qianfan.baidubce.com/v2",
        "models": ["ernie-4.5-turbo-128k", "ernie-x1-turbo-32k"],
        "env": ["WB_ERNIE_API_KEY", "QIANFAN_API_KEY"],
        "key_hint": "…",
        "docs": "https://cloud.baidu.com/product/wenxinworkshop",
        "notes": "千帆 v2 OpenAI 兼容。",
    },
    {
        "id": "spark",
        "name": "iFlytek Spark",
        "name_zh": "讯飞星火",
        "category": "国内",
        "base_url": "https://spark-api-open.xf-yun.com/v1",
        "models": ["4.0Ultra", "generalv3.5"],
        "env": ["WB_SPARK_API_KEY", "SPARK_API_KEY"],
        "key_hint": "…",
        "docs": "https://xinghuo.xfyun.cn",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "yi",
        "name": "01.AI Yi",
        "name_zh": "零一万物 Yi",
        "category": "国内",
        "base_url": "https://api.lingyiwanwu.com/v1",
        "models": ["yi-lightning", "yi-large"],
        "env": ["WB_YI_API_KEY", "YI_API_KEY"],
        "key_hint": "…",
        "docs": "https://platform.lingyiwanwu.com",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "siliconflow",
        "name": "SiliconFlow",
        "name_zh": "硅基流动",
        "category": "聚合平台",
        "base_url": "https://api.siliconflow.cn/v1",
        "models": ["deepseek-ai/DeepSeek-V3.1", "Qwen/Qwen3-Coder-480B-A35B-Instruct"],
        "env": ["WB_SILICONFLOW_API_KEY", "SILICONFLOW_API_KEY"],
        "key_hint": "sk-…",
        "docs": "https://cloud.siliconflow.cn",
        "notes": "OpenAI 兼容聚合平台。",
    },
    {
        "id": "groq",
        "name": "Groq",
        "name_zh": "Groq",
        "category": "国际",
        "base_url": "https://api.groq.com/openai/v1",
        "models": ["llama-3.3-70b-versatile", "kimi-k2-instruct"],
        "env": ["WB_GROQ_API_KEY", "GROQ_API_KEY"],
        "key_hint": "gsk_…",
        "docs": "https://console.groq.com",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "together",
        "name": "Together AI",
        "name_zh": "Together AI",
        "category": "国际",
        "base_url": "https://api.together.xyz/v1",
        "models": ["deepseek-ai/DeepSeek-V3.1", "Qwen/Qwen3-Coder"],
        "env": ["WB_TOGETHER_API_KEY", "TOGETHER_API_KEY"],
        "key_hint": "…",
        "docs": "https://api.together.ai",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "fireworks",
        "name": "Fireworks AI",
        "name_zh": "Fireworks AI",
        "category": "国际",
        "base_url": "https://api.fireworks.ai/inference/v1",
        "models": ["accounts/fireworks/models/deepseek-v3", "accounts/fireworks/models/qwen3-coder"],
        "env": ["WB_FIREWORKS_API_KEY", "FIREWORKS_API_KEY"],
        "key_hint": "…",
        "docs": "https://fireworks.ai",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "cerebras",
        "name": "Cerebras",
        "name_zh": "Cerebras",
        "category": "国际",
        "base_url": "https://api.cerebras.ai/v1",
        "models": ["llama-3.3-70b", "qwen-3-coder-480b"],
        "env": ["WB_CEREBRAS_API_KEY", "CEREBRAS_API_KEY"],
        "key_hint": "csk-…",
        "docs": "https://cloud.cerebras.ai",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "sambanova",
        "name": "SambaNova",
        "name_zh": "SambaNova",
        "category": "国际",
        "base_url": "https://api.sambanova.ai/v1",
        "models": ["DeepSeek-V3.1", "Meta-Llama-3.3-70B-Instruct"],
        "env": ["WB_SAMBANOVA_API_KEY", "SAMBANOVA_API_KEY"],
        "key_hint": "…",
        "docs": "https://cloud.sambanova.ai",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "nebius",
        "name": "Nebius",
        "name_zh": "Nebius",
        "category": "国际",
        "base_url": "https://api.studio.nebius.com/v1",
        "models": ["deepseek-ai/DeepSeek-V3.1", "Qwen/Qwen3-Coder-480B"],
        "env": ["WB_NEBIUS_API_KEY", "NEBIUS_API_KEY"],
        "key_hint": "…",
        "docs": "https://studio.nebius.com",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "novita",
        "name": "Novita AI",
        "name_zh": "Novita AI",
        "category": "国际",
        "base_url": "https://api.novita.ai/v3/openai",
        "models": ["deepseek/deepseek-v3.1", "qwen/qwen3-coder"],
        "env": ["WB_NOVITA_API_KEY", "NOVITA_API_KEY"],
        "key_hint": "…",
        "docs": "https://novita.ai",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "ollama",
        "name": "Ollama (local)",
        "name_zh": "Ollama 本地模型",
        "category": "本地/自建",
        "base_url": "http://127.0.0.1:11434/v1",
        "models": ["qwen3:8b", "llama3.2:3b", "deepseek-r1:8b"],
        "env": ["WB_OLLAMA_API_KEY", "OLLAMA_API_KEY"],
        "key_hint": "(本地无需密钥，填 ollama 即可)",
        "docs": "https://ollama.com",
        "notes": "本地推理，无需云端密钥；为通过建板门禁仍需填写占位 Key。",
    },
    {
        "id": "github-models",
        "name": "GitHub Models",
        "name_zh": "GitHub Models",
        "category": "国际",
        "base_url": "https://models.github.ai/inference",
        "models": ["openai/gpt-4o", "deepseek/DeepSeek-V3-0324", "meta/Llama-3.3-70B-Instruct"],
        "env": ["WB_GITHUB_MODELS_API_KEY", "GITHUB_MODELS_API_KEY"],
        "key_hint": "ghp_… / github_pat_…",
        "docs": "https://github.com/marketplace/models",
        "notes": "GitHub PAT 作为密钥；模型 ID 形如 publisher/model。",
    },
    {
        "id": "azure-openai",
        "name": "Azure OpenAI",
        "name_zh": "微软 Azure OpenAI",
        "category": "云平台",
        "base_url": "https://YOUR-RESOURCE.openai.azure.com/openai/v1",
        "models": ["gpt-5", "gpt-4.1", "gpt-4o", "o4-mini"],
        "env": ["WB_AZURE_OPENAI_API_KEY", "AZURE_OPENAI_API_KEY"],
        "key_hint": "Azure API Key",
        "docs": "https://learn.microsoft.com/azure/ai-services/openai/",
        "notes": "把 YOUR-RESOURCE 换成 Azure 资源名；模型字段填部署名（Deployment Name）。自动附加 api-key 请求头。",
    },
    {
        "id": "vertex-ai",
        "name": "Google Vertex AI",
        "name_zh": "Google Vertex AI",
        "category": "云平台",
        "base_url": "https://us-central1-aiplatform.googleapis.com/v1/projects/YOUR_PROJECT/locations/us-central1/endpoints/openapi",
        "models": ["google/gemini-2.5-pro", "meta/llama-3.3-70b-instruct-maas"],
        "env": ["WB_VERTEX_API_KEY", "GOOGLE_OAUTH_ACCESS_TOKEN"],
        "key_hint": "OAuth2 Access Token",
        "docs": "https://cloud.google.com/vertex-ai/generative-ai/docs/migrate/openai/overview",
        "notes": "把 YOUR_PROJECT 换成 GCP 项目 ID；api_key 填短期 OAuth2 Access Token（gcloud auth print-access-token）。",
    },
    {
        "id": "perplexity",
        "name": "Perplexity",
        "name_zh": "Perplexity",
        "category": "国际",
        "base_url": "https://api.perplexity.ai",
        "models": ["sonar-pro", "sonar", "sonar-reasoning-pro"],
        "env": ["WB_PERPLEXITY_API_KEY", "PERPLEXITY_API_KEY"],
        "key_hint": "pplx-…",
        "docs": "https://docs.perplexity.ai",
        "notes": "OpenAI 兼容的联网搜索模型。",
    },
    {
        "id": "meta-llama",
        "name": "Meta Llama API",
        "name_zh": "Meta Llama API",
        "category": "国际",
        "base_url": "https://api.llama.com/compat/v1",
        "models": ["Llama-4-Maverick-17B-128E-Instruct-FP8", "Llama-4-Scout-17B-16E-Instruct", "Llama-3.3-70B-Instruct"],
        "env": ["WB_META_LLAMA_API_KEY", "LLAMA_API_KEY"],
        "key_hint": "LLM|…",
        "docs": "https://llama.developer.meta.com",
        "notes": "Meta 官方 Llama API 的 OpenAI 兼容端点。",
    },
    {
        "id": "ai21",
        "name": "AI21 Labs",
        "name_zh": "AI21 Labs",
        "category": "国际",
        "base_url": "https://api.ai21.com/studio/v1",
        "models": ["jamba-1.5-large", "jamba-1.5-mini"],
        "env": ["WB_AI21_API_KEY", "AI21_API_KEY"],
        "key_hint": "…",
        "docs": "https://docs.ai21.com",
        "notes": "AI21 Jamba OpenAI 兼容端点。",
    },
    {
        "id": "upstage",
        "name": "Upstage",
        "name_zh": "Upstage（韩国）",
        "category": "国际",
        "base_url": "https://api.upstage.ai/v1/solar",
        "models": ["solar-pro2", "solar-mini"],
        "env": ["WB_UPSTAGE_API_KEY", "UPSTAGE_API_KEY"],
        "key_hint": "up_…",
        "docs": "https://console.upstage.ai",
        "notes": "韩国 Upstage Solar 模型，OpenAI 兼容。",
    },
    {
        "id": "sarvam",
        "name": "Sarvam AI",
        "name_zh": "Sarvam AI（印度）",
        "category": "国际",
        "base_url": "https://api.sarvam.ai/v1",
        "models": ["sarvam-m"],
        "env": ["WB_SARVAM_API_KEY", "SARVAM_API_KEY"],
        "key_hint": "…",
        "docs": "https://dashboard.sarvam.ai",
        "notes": "印度 Sarvam AI OpenAI 兼容端点。",
    },
    {
        "id": "nvidia",
        "name": "NVIDIA NIM",
        "name_zh": "NVIDIA NIM",
        "category": "国际",
        "base_url": "https://integrate.api.nvidia.com/v1",
        "models": ["deepseek-ai/deepseek-r1", "meta/llama-3.3-70b-instruct", "qwen/qwen2.5-coder-32b-instruct"],
        "env": ["WB_NVIDIA_API_KEY", "NVIDIA_API_KEY", "NGC_API_KEY"],
        "key_hint": "nvapi-…",
        "docs": "https://build.nvidia.com",
        "notes": "NVIDIA NIM 托管推理，OpenAI 兼容。",
    },
    {
        "id": "databricks",
        "name": "Databricks",
        "name_zh": "Databricks",
        "category": "云平台",
        "base_url": "https://YOUR-WORKSPACE.cloud.databricks.com/serving-endpoints",
        "models": ["databricks-meta-llama-3-3-70b-instruct", "databricks-claude-sonnet-4"],
        "env": ["WB_DATABRICKS_API_KEY", "DATABRICKS_TOKEN"],
        "key_hint": "dapi…",
        "docs": "https://docs.databricks.com/aws/en/machine-learning/foundation-model-apis/",
        "notes": "把 YOUR-WORKSPACE 换成工作区域名；密钥填 Databricks PAT；模型字段填 serving endpoint 名称。",
    },
    {
        "id": "cloudflare",
        "name": "Cloudflare Workers AI",
        "name_zh": "Cloudflare Workers AI",
        "category": "云平台",
        "base_url": "https://api.cloudflare.com/client/v4/accounts/YOUR_ACCOUNT_ID/ai/v1",
        "models": ["@cf/meta/llama-3.3-70b-instruct-fp8-fast", "@cf/qwen/qwen3-30b-a3b-fp8"],
        "env": ["WB_CLOUDFLARE_API_KEY", "CLOUDFLARE_API_TOKEN"],
        "key_hint": "Cloudflare API Token",
        "docs": "https://developers.cloudflare.com/workers-ai/configuration/open-ai-compatibility/",
        "notes": "把 YOUR_ACCOUNT_ID 换成 Cloudflare Account ID；密钥填 Workers AI API Token。",
    },
    {
        "id": "openrouter",
        "name": "OpenRouter",
        "name_zh": "OpenRouter（全球聚合）",
        "category": "聚合平台",
        "base_url": "https://openrouter.ai/api/v1",
        "models": ["openai/gpt-4o", "anthropic/claude-sonnet-4.5", "google/gemini-2.5-pro", "deepseek/deepseek-chat-v3.1", "qwen/qwen3-coder", "x-ai/grok-4"],
        "env": ["WB_OPENROUTER_API_KEY", "OPENROUTER_API_KEY"],
        "key_hint": "sk-or-…",
        "docs": "https://openrouter.ai/keys",
        "notes": "一个 Key 调用全球数百个模型，OpenAI 兼容。",
    },
    {
        "id": "deepinfra",
        "name": "DeepInfra",
        "name_zh": "DeepInfra",
        "category": "国际",
        "base_url": "https://api.deepinfra.com/v1/openai",
        "models": ["deepseek-ai/DeepSeek-V3.1", "Qwen/Qwen3-Coder-480B-A35B-Instruct", "meta-llama/Llama-3.3-70B-Instruct"],
        "env": ["WB_DEEPINFRA_API_KEY", "DEEPINFRA_API_KEY"],
        "key_hint": "…",
        "docs": "https://deepinfra.com",
        "notes": "OpenAI 兼容推理平台。",
    },
    {
        "id": "lambda",
        "name": "Lambda",
        "name_zh": "Lambda",
        "category": "国际",
        "base_url": "https://api.lambda.ai/v1",
        "models": ["deepseek-v3-1", "qwen3-coder-480b-a35b-instruct", "llama-3.3-70b-instruct"],
        "env": ["WB_LAMBDA_API_KEY", "LAMBDA_API_KEY"],
        "key_hint": "…",
        "docs": "https://cloud.lambda.ai",
        "notes": "Lambda Inference API，OpenAI 兼容。",
    },
    {
        "id": "hyperbolic",
        "name": "Hyperbolic",
        "name_zh": "Hyperbolic",
        "category": "国际",
        "base_url": "https://api.hyperbolic.xyz/v1",
        "models": ["deepseek-ai/DeepSeek-V3", "Qwen/Qwen3-Coder-480B-A35B-Instruct"],
        "env": ["WB_HYPERBOLIC_API_KEY", "HYPERBOLIC_API_KEY"],
        "key_hint": "…",
        "docs": "https://app.hyperbolic.xyz",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "baseten",
        "name": "Baseten",
        "name_zh": "Baseten",
        "category": "国际",
        "base_url": "https://inference.baseten.co/v1",
        "models": ["deepseek-ai/DeepSeek-V3.1", "openai/gpt-oss-120b"],
        "env": ["WB_BASETEN_API_KEY", "BASETEN_API_KEY"],
        "key_hint": "…",
        "docs": "https://docs.baseten.co",
        "notes": "Baseten Model APIs，OpenAI 兼容。",
    },
    {
        "id": "featherless",
        "name": "Featherless AI",
        "name_zh": "Featherless AI",
        "category": "国际",
        "base_url": "https://api.featherless.ai/v1",
        "models": ["meta-llama/Llama-3.3-70B-Instruct", "Qwen/Qwen3-32B"],
        "env": ["WB_FEATHERLESS_API_KEY", "FEATHERLESS_API_KEY"],
        "key_hint": "…",
        "docs": "https://featherless.ai",
        "notes": "开源模型托管，OpenAI 兼容。",
    },
    {
        "id": "venice",
        "name": "Venice AI",
        "name_zh": "Venice AI",
        "category": "国际",
        "base_url": "https://api.venice.ai/api/v1",
        "models": ["llama-3.3-70b", "qwen3-235b"],
        "env": ["WB_VENICE_API_KEY", "VENICE_API_KEY"],
        "key_hint": "…",
        "docs": "https://venice.ai",
        "notes": "OpenAI 兼容。",
    },
    {
        "id": "chutes",
        "name": "Chutes",
        "name_zh": "Chutes",
        "category": "国际",
        "base_url": "https://llm.chutes.ai/v1",
        "models": ["deepseek-ai/DeepSeek-V3-0324", "Qwen/Qwen3-Coder-480B-A35B-Instruct"],
        "env": ["WB_CHUTES_API_KEY", "CHUTES_API_KEY"],
        "key_hint": "cpk_…",
        "docs": "https://chutes.ai",
        "notes": "OpenAI 兼容去中心化推理平台。",
    },
    {
        "id": "requesty",
        "name": "Requesty",
        "name_zh": "Requesty（路由）",
        "category": "聚合平台",
        "base_url": "https://router.requesty.ai/v1",
        "models": ["openai/gpt-4o", "anthropic/claude-sonnet-4-5", "deepseek/deepseek-chat"],
        "env": ["WB_REQUESTY_API_KEY", "REQUESTY_API_KEY"],
        "key_hint": "rq-…",
        "docs": "https://requesty.ai",
        "notes": "OpenAI 兼容多模型路由。",
    },
    {
        "id": "aimlapi",
        "name": "AIML API",
        "name_zh": "AIML API",
        "category": "聚合平台",
        "base_url": "https://api.aimlapi.com/v1",
        "models": ["gpt-4o", "claude-sonnet-4-5", "deepseek-chat", "gemini-2.5-pro"],
        "env": ["WB_AIMLAPI_API_KEY", "AIMLAPI_API_KEY"],
        "key_hint": "…",
        "docs": "https://aimlapi.com",
        "notes": "多模型聚合平台，OpenAI 兼容。",
    },
    {
        "id": "cometapi",
        "name": "CometAPI",
        "name_zh": "CometAPI",
        "category": "聚合平台",
        "base_url": "https://api.cometapi.com/v1",
        "models": ["gpt-4o", "claude-sonnet-4-5", "deepseek-chat", "gemini-2.5-pro"],
        "env": ["WB_COMETAPI_API_KEY", "COMETAPI_API_KEY"],
        "key_hint": "sk-…",
        "docs": "https://www.cometapi.com",
        "notes": "多模型聚合平台，OpenAI 兼容。",
    },
    {
        "id": "ovhcloud",
        "name": "OVHcloud AI Endpoints",
        "name_zh": "OVHcloud AI Endpoints",
        "category": "国际",
        "base_url": "https://oai.endpoints.kepler.ai.cloud.ovh.net/v1",
        "models": ["Meta-Llama-3_3-70B-Instruct", "Qwen3-32B"],
        "env": ["WB_OVH_API_KEY", "OVH_AI_ENDPOINTS_ACCESS_TOKEN"],
        "key_hint": "…",
        "docs": "https://www.ovhcloud.com/en/public-cloud/ai-endpoints/",
        "notes": "欧洲 OVHcloud AI Endpoints，OpenAI 兼容。",
    },
    {
        "id": "scaleway",
        "name": "Scaleway",
        "name_zh": "Scaleway（欧洲）",
        "category": "国际",
        "base_url": "https://api.scaleway.ai/v1",
        "models": ["llama-3.3-70b-instruct", "qwen3-coder-30b-a3b-instruct"],
        "env": ["WB_SCALEWAY_API_KEY", "SCW_SECRET_KEY"],
        "key_hint": "…",
        "docs": "https://www.scaleway.com/en/ai/",
        "notes": "欧洲 Scaleway Generative APIs，OpenAI 兼容。",
    },
    {
        "id": "ionos",
        "name": "IONOS AI Model Hub",
        "name_zh": "IONOS AI Model Hub",
        "category": "国际",
        "base_url": "https://openai.inference.de-txl.ionos.com/v1",
        "models": ["meta-llama/Llama-3.3-70B-Instruct", "mistralai/Mistral-Small-24B-Instruct-2501"],
        "env": ["WB_IONOS_API_KEY", "IONOS_API_KEY"],
        "key_hint": "…",
        "docs": "https://docs.ionos.com/cloud/ai-model-hub",
        "notes": "德国 IONOS AI Model Hub，OpenAI 兼容。",
    },
    {
        "id": "friendli",
        "name": "FriendliAI",
        "name_zh": "FriendliAI（韩国）",
        "category": "国际",
        "base_url": "https://api.friendli.ai/serverless/v1",
        "models": ["meta-llama-3.3-70b-instruct", "Qwen/Qwen3-32B"],
        "env": ["WB_FRIENDLI_API_KEY", "FRIENDLI_TOKEN"],
        "key_hint": "…",
        "docs": "https://friendli.ai",
        "notes": "韩国 FriendliAI Serverless，OpenAI 兼容。",
    },
    {
        "id": "qwen-intl",
        "name": "Qwen (Model Studio Intl)",
        "name_zh": "通义千问（国际站）",
        "category": "国内",
        "base_url": "https://dashscope-intl.aliyuncs.com/compatible-mode/v1",
        "models": ["qwen-max", "qwen-plus", "qwen3-coder-plus"],
        "env": ["WB_QWEN_INTL_API_KEY", "DASHSCOPE_INTL_API_KEY"],
        "key_hint": "sk-…",
        "docs": "https://www.alibabacloud.com/help/model-studio",
        "notes": "阿里云 Model Studio 国际站 OpenAI 兼容模式。",
    },
    {
        "id": "kimi-intl",
        "name": "Kimi (Moonshot Global)",
        "name_zh": "Kimi（月之暗面国际站）",
        "category": "国内",
        "base_url": "https://api.moonshot.ai/v1",
        "models": ["kimi-k2-0905-preview", "moonshot-v1-32k"],
        "env": ["WB_KIMI_INTL_API_KEY", "MOONSHOT_INTL_API_KEY"],
        "key_hint": "sk-…",
        "docs": "https://platform.moonshot.ai",
        "notes": "Moonshot AI 国际站 OpenAI 兼容端点。",
    },
    {
        "id": "glm-intl",
        "name": "Z.ai (GLM Global)",
        "name_zh": "智谱 Z.ai（国际站）",
        "category": "国内",
        "base_url": "https://api.z.ai/api/paas/v4",
        "models": ["glm-4.6", "glm-4.5-air"],
        "env": ["WB_GLM_INTL_API_KEY", "ZAI_API_KEY"],
        "key_hint": "id.secret",
        "docs": "https://docs.z.ai",
        "notes": "智谱国际站 Z.ai OpenAI 兼容端点。",
    },
    {
        "id": "doubao-intl",
        "name": "BytePlus ModelArk",
        "name_zh": "豆包（BytePlus 国际站）",
        "category": "国内",
        "base_url": "https://ark.ap-southeast.bytepluses.com/api/v3",
        "models": ["seed-1-6-250615", "seed-1-6-flash-250715"],
        "env": ["WB_DOUBAO_INTL_API_KEY", "BYTEPLUS_ARK_API_KEY"],
        "key_hint": "ARK API Key",
        "docs": "https://docs.byteplus.com/en/docs/ModelArk",
        "notes": "BytePlus ModelArk 国际站，模型字段填接入点 ID 或模型名。",
    },
    {
        "id": "minimax-intl",
        "name": "MiniMax (Global)",
        "name_zh": "MiniMax（国际站）",
        "category": "国内",
        "base_url": "https://api.minimax.io/v1",
        "models": ["MiniMax-M2", "MiniMax-Text-01"],
        "env": ["WB_MINIMAX_INTL_API_KEY", "MINIMAX_INTL_API_KEY"],
        "key_hint": "…",
        "docs": "https://platform.minimax.io",
        "notes": "MiniMax 国际站 OpenAI 兼容端点。",
    },
    {
        "id": "sensetime",
        "name": "SenseTime SenseNova",
        "name_zh": "商汤日日新",
        "category": "国内",
        "base_url": "https://api.sensenova.cn/compatible-mode/v1",
        "models": ["SenseNova-V6-Pro", "SenseNova-V6-Turbo"],
        "env": ["WB_SENSETIME_API_KEY", "SENSENOVA_API_KEY"],
        "key_hint": "…",
        "docs": "https://platform.sensenova.cn",
        "notes": "商汤日日新 OpenAI 兼容模式。",
    },
    {
        "id": "modelscope",
        "name": "ModelScope (魔搭)",
        "name_zh": "魔搭 ModelScope",
        "category": "国内",
        "base_url": "https://api-inference.modelscope.cn/v1",
        "models": ["Qwen/Qwen3-Coder-480B-A35B-Instruct", "deepseek-ai/DeepSeek-V3.1"],
        "env": ["WB_MODELSCOPE_API_KEY", "MODELSCOPE_API_KEY", "MODELSCOPE_SDK_TOKEN"],
        "key_hint": "ms-…",
        "docs": "https://modelscope.cn",
        "notes": "魔搭 API-Inference OpenAI 兼容端点。",
    },
    {
        "id": "gitee-ai",
        "name": "Gitee AI (模力方舟)",
        "name_zh": "Gitee AI 模力方舟",
        "category": "国内",
        "base_url": "https://ai.gitee.com/v1",
        "models": ["Qwen3-235B-A22B", "DeepSeek-V3.1"],
        "env": ["WB_GITEE_AI_API_KEY", "GITEE_AI_API_KEY"],
        "key_hint": "…",
        "docs": "https://ai.gitee.com",
        "notes": "Gitee AI 模力方舟 OpenAI 兼容端点。",
    },
    {
        "id": "longcat",
        "name": "LongCat (Meituan)",
        "name_zh": "美团 LongCat",
        "category": "国内",
        "base_url": "https://api.longcat.chat/openai/v1",
        "models": ["LongCat-Flash-Chat", "LongCat-Flash-Thinking"],
        "env": ["WB_LONGCAT_API_KEY", "LONGCAT_API_KEY"],
        "key_hint": "…",
        "docs": "https://longcat.chat/platform",
        "notes": "美团 LongCat 开放平台 OpenAI 兼容端点。",
    },
    {
        "id": "lmstudio",
        "name": "LM Studio (local)",
        "name_zh": "LM Studio 本地模型",
        "category": "本地/自建",
        "base_url": "http://127.0.0.1:1234/v1",
        "models": ["qwen2.5-7b-instruct", "llama-3.2-3b-instruct"],
        "env": ["WB_LMSTUDIO_API_KEY", "LMSTUDIO_API_KEY"],
        "key_hint": "(本地无需密钥，填 lm-studio 即可)",
        "docs": "https://lmstudio.ai",
        "notes": "LM Studio 本地 OpenAI 兼容服务。",
    },
    {
        "id": "vllm",
        "name": "vLLM (self-hosted)",
        "name_zh": "vLLM 自建服务",
        "category": "本地/自建",
        "base_url": "http://127.0.0.1:8000/v1",
        "models": ["Qwen/Qwen3-8B", "deepseek-ai/DeepSeek-V3"],
        "env": ["WB_VLLM_API_KEY", "VLLM_API_KEY"],
        "key_hint": "(本地无需密钥，填 vllm 即可)",
        "docs": "https://docs.vllm.ai",
        "notes": "vLLM OpenAI 兼容服务，模型 ID 填启动时的 --served-model-name。",
    },
    {
        "id": "llamacpp",
        "name": "llama.cpp server",
        "name_zh": "llama.cpp 本地服务",
        "category": "本地/自建",
        "base_url": "http://127.0.0.1:8080/v1",
        "models": ["local-model"],
        "env": ["WB_LLAMACPP_API_KEY", "LLAMACPP_API_KEY"],
        "key_hint": "(本地无需密钥，填 local 即可)",
        "docs": "https://github.com/ggml-org/llama.cpp",
        "notes": "llama-server OpenAI 兼容端点。",
    },
    {
        "id": "localai",
        "name": "LocalAI",
        "name_zh": "LocalAI",
        "category": "本地/自建",
        "base_url": "http://127.0.0.1:8080/v1",
        "models": ["llama-3.2-3b-instruct", "qwen2.5-7b-instruct"],
        "env": ["WB_LOCALAI_API_KEY", "LOCALAI_API_KEY"],
        "key_hint": "(本地无需密钥，填 localai 即可)",
        "docs": "https://localai.io",
        "notes": "LocalAI OpenAI 兼容端点。",
    },
    {
        "id": "jan",
        "name": "Jan (local)",
        "name_zh": "Jan 本地模型",
        "category": "本地/自建",
        "base_url": "http://127.0.0.1:1337/v1",
        "models": ["local-model"],
        "env": ["WB_JAN_API_KEY", "JAN_API_KEY"],
        "key_hint": "(本地无需密钥，填 jan 即可)",
        "docs": "https://jan.ai",
        "notes": "Jan 本地 OpenAI 兼容服务。",
    },
    {
        "id": "xinference",
        "name": "Xinference",
        "name_zh": "Xinference",
        "category": "本地/自建",
        "base_url": "http://127.0.0.1:9997/v1",
        "models": ["qwen3", "llama-3.3-70b-instruct"],
        "env": ["WB_XINFERENCE_API_KEY", "XINFERENCE_API_KEY"],
        "key_hint": "(本地无需密钥，填 xinference 即可)",
        "docs": "https://inference.readthedocs.io",
        "notes": "Xinference OpenAI 兼容端点。",
    },
    {
        "id": "textgen",
        "name": "Text Generation WebUI",
        "name_zh": "Text Generation WebUI",
        "category": "本地/自建",
        "base_url": "http://127.0.0.1:5000/v1",
        "models": ["local-model"],
        "env": ["WB_TEXTGEN_API_KEY", "TEXTGEN_API_KEY"],
        "key_hint": "(本地无需密钥，填 local 即可)",
        "docs": "https://github.com/oobabooga/text-generation-webui",
        "notes": "oobabooga Text Generation WebUI 的 OpenAI 兼容 API。",
    },
    {
        "id": "docker-model",
        "name": "Docker Model Runner",
        "name_zh": "Docker Model Runner",
        "category": "本地/自建",
        "base_url": "http://localhost:12434/engines/v1",
        "models": ["ai/qwen3", "ai/smollm2"],
        "env": ["WB_DOCKER_MODEL_API_KEY", "DOCKER_MODEL_API_KEY"],
        "key_hint": "(本地无需密钥，填 docker 即可)",
        "docs": "https://docs.docker.com/ai/model-runner/",
        "notes": "Docker Desktop 自带模型运行器的 OpenAI 兼容端点。",
    },
    {
        "id": "litellm",
        "name": "LiteLLM Proxy",
        "name_zh": "LiteLLM 自建网关",
        "category": "本地/自建",
        "base_url": "http://127.0.0.1:4000/v1",
        "models": ["gpt-4o", "claude-sonnet-4-5", "deepseek-chat"],
        "env": ["WB_LITELLM_API_KEY", "LITELLM_MASTER_KEY"],
        "key_hint": "LiteLLM Master Key",
        "docs": "https://docs.litellm.ai",
        "notes": "自建 LiteLLM 代理网关，统一转发全球 100+ 模型。",
    },
    {
        "id": "oneapi",
        "name": "One API / New API",
        "name_zh": "One API / New API 网关",
        "category": "本地/自建",
        "base_url": "http://127.0.0.1:3000/v1",
        "models": ["gpt-4o", "deepseek-chat", "claude-sonnet-4-5"],
        "env": ["WB_ONEAPI_API_KEY", "ONEAPI_API_KEY"],
        "key_hint": "sk-…（渠道令牌）",
        "docs": "https://github.com/songquanpeng/one-api",
        "notes": "自建 One API / New API 网关，OpenAI 兼容。",
    },
    {
        "id": "custom",
        "name": "Custom OpenAI-compatible",
        "name_zh": "自定义（OpenAI 兼容）",
        "category": "自定义",
        "base_url": "http://127.0.0.1:8000/v1",
        "models": ["custom-model"],
        "env": ["WB_CUSTOM_API_KEY", "CUSTOM_LLM_API_KEY"],
        "key_hint": "任意",
        "docs": "",
        "notes": "填写任意 OpenAI 兼容网关的 base_url 与模型 ID（不在列表里的厂商都可在这里接入）。",
    },
]
PROVIDER_BY_ID: dict[str, dict[str, Any]] = {p["id"]: p for p in PROVIDERS}
FEATURED_IDS: list[str] = [p["id"] for p in PROVIDERS if p.get("featured")]
# Local / self-hosted OpenAI-compatible servers that can run without a real cloud API key.
LOCAL_PROVIDER_IDS: set[str] = {
    "ollama", "lmstudio", "vllm", "llamacpp", "localai", "jan", "xinference", "textgen", "docker-model",
}

_LOCK = threading.RLock()


def config_path() -> Path:
    override = os.environ.get("WB_PROVIDERS_FILE")
    return Path(override) if override else cat.data_dir() / "providers.json"


def _load() -> dict[str, Any]:
    path = config_path()
    if not path.exists():
        return {"version": CONFIG_VERSION, "default": "deepseek", "providers": {}}
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            raise ValueError("bad providers file")
    except Exception:  # noqa: BLE001
        data = {"version": CONFIG_VERSION, "default": "deepseek", "providers": {}}
    data.setdefault("default", "deepseek")
    data.setdefault("providers", {})
    return data


def _save(data: dict[str, Any]) -> None:
    path = config_path()
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_suffix(".tmp")
    tmp.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    os.replace(tmp, path)
    try:
        os.chmod(path, 0o600)
    except Exception:  # noqa: BLE001
        pass


def mask_key(key: str) -> str:
    key = (key or "").strip()
    if not key:
        return ""
    if len(key) <= 8:
        return key[:2] + "…" + key[-2:]
    return key[:4] + "…" + key[-4:]


def _env_key(spec: dict[str, Any]) -> str:
    for name in spec.get("env") or []:
        value = os.environ.get(name, "").strip()
        if value:
            return value
    return ""


def _entry(pid: str, stored: dict[str, Any] | None = None) -> dict[str, Any]:
    spec = PROVIDER_BY_ID[pid]
    stored = stored or {}
    key = str(stored.get("api_key") or "").strip()
    env_key = "" if key else _env_key(spec)
    effective = key or env_key
    models = list(spec.get("models") or [])
    for extra in stored.get("extra_models") or []:
        if extra and extra not in models:
            models.append(extra)
    model = str(stored.get("model") or (models[0] if models else "")).strip()
    if model and model not in models:
        models.insert(0, model)
    return {
        "id": pid,
        "name": spec["name"],
        "name_zh": spec.get("name_zh", spec["name"]),
        "category": spec.get("category", ""),
        "featured": bool(spec.get("featured")),
        "base_url": str(stored.get("base_url") or spec["base_url"]),
        "default_base_url": spec["base_url"],
        "models": models,
        "model": model,
        "env": list(spec.get("env") or []),
        "key_hint": spec.get("key_hint", ""),
        "docs": spec.get("docs", ""),
        "notes": spec.get("notes", ""),
        "has_key": bool(effective),
        "key_source": "stored" if key else ("env" if env_key else ""),
        "key_masked": mask_key(effective),
        "updated_at": stored.get("updated_at", ""),
    }


def list_providers() -> dict[str, Any]:
    with _LOCK:
        data = _load()
    entries = [_entry(p["id"], (data.get("providers") or {}).get(p["id"])) for p in PROVIDERS]
    return {
        "default": data.get("default") or "deepseek",
        "fallback": data.get("fallback") or [],
        "providers": entries,
        "configured": [e["id"] for e in entries if e["has_key"]],
        "featured": FEATURED_IDS,
        "count": len(entries),
    }


def get_provider(pid: str) -> dict[str, Any]:
    pid = (pid or "").strip().lower()
    if pid not in PROVIDER_BY_ID:
        raise KeyError(f"unknown provider: {pid}")
    with _LOCK:
        data = _load()
    entry = _entry(pid, (data.get("providers") or {}).get(pid))
    entry["is_default"] = (data.get("default") or "") == pid
    return entry


def set_provider(pid: str, *, api_key: str | None = None, model: str | None = None,
                 base_url: str | None = None, make_default: bool = False) -> dict[str, Any]:
    pid = (pid or "").strip().lower()
    if pid not in PROVIDER_BY_ID:
        raise KeyError(f"unknown provider: {pid}")
    with _LOCK:
        data = _load()
        stored = dict((data.get("providers") or {}).get(pid) or {})
        if api_key is not None:
            key = api_key.strip()
            if key:
                stored["api_key"] = key
            else:
                stored.pop("api_key", None)
        if model is not None and model.strip():
            stored["model"] = model.strip()
            extras = list(stored.get("extra_models") or [])
            if stored["model"] not in (PROVIDER_BY_ID[pid].get("models") or []) and stored["model"] not in extras:
                extras.append(stored["model"])
            stored["extra_models"] = extras
        if base_url is not None and base_url.strip():
            stored["base_url"] = base_url.strip()
        stored["updated_at"] = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        data.setdefault("providers", {})[pid] = stored
        if make_default:
            data["default"] = pid
        _save(data)
    return get_provider(pid)


def remove_provider_key(pid: str) -> dict[str, Any]:
    pid = (pid or "").strip().lower()
    with _LOCK:
        data = _load()
        stored = dict((data.get("providers") or {}).get(pid) or {})
        stored.pop("api_key", None)
        data.setdefault("providers", {})[pid] = stored
        _save(data)
    return get_provider(pid)


def set_default(pid: str, model: str | None = None) -> dict[str, Any]:
    pid = (pid or "").strip().lower()
    if pid not in PROVIDER_BY_ID:
        raise KeyError(f"unknown provider: {pid}")
    with _LOCK:
        data = _load()
        data["default"] = pid
        if model:
            stored = dict((data.get("providers") or {}).get(pid) or {})
            stored["model"] = model.strip()
            data.setdefault("providers", {})[pid] = stored
        _save(data)
    return get_provider(pid)


def resolve(pid: str | None = None, model: str | None = None) -> dict[str, Any]:
    """Resolve the effective connection config (includes the raw key; internal use only)."""
    with _LOCK:
        data = _load()
    pid = (pid or data.get("default") or "deepseek").strip().lower()
    if pid not in PROVIDER_BY_ID:
        raise KeyError(f"unknown provider: {pid}")
    stored = (data.get("providers") or {}).get(pid) or {}
    spec = PROVIDER_BY_ID[pid]
    key = str(stored.get("api_key") or "").strip() or _env_key(spec)
    models = list(spec.get("models") or [])
    return {
        "id": pid,
        "base_url": str(stored.get("base_url") or spec["base_url"]).rstrip("/"),
        "api_key": key,
        "model": (model or stored.get("model") or (models[0] if models else "")).strip(),
    }


def _client(cfg: dict[str, Any], timeout: float = 60.0):
    import httpx
    from openai import OpenAI

    http_client = httpx.Client(trust_env=False, timeout=httpx.Timeout(timeout, connect=15.0))
    base_url = str(cfg.get("base_url") or "")
    default_headers: dict[str, str] = {}
    # Azure OpenAI's OpenAI-compatible v1 endpoint expects the `api-key` header.
    if "openai.azure.com" in base_url.lower() and cfg.get("api_key"):
        default_headers["api-key"] = str(cfg["api_key"])
    kwargs: dict[str, Any] = {
        "base_url": base_url, "api_key": cfg["api_key"] or "not-needed", "timeout": timeout,
        "max_retries": 0, "http_client": http_client,
    }
    if default_headers:
        kwargs["default_headers"] = default_headers
    return OpenAI(**kwargs)


def _create_chat_completion(client, kwargs: dict[str, Any]):
    """Create a chat completion, adapting parameters for strict providers/models.

    Handles: response_format rejected, max_tokens -> max_completion_tokens,
    temperature rejected by reasoning models.  Raises the last error otherwise.
    """
    kw = dict(kwargs)
    last_exc: Exception | None = None
    for _ in range(4):
        try:
            return client.chat.completions.create(**kw)
        except Exception as exc:  # noqa: BLE001
            last_exc = exc
            msg = str(exc).lower()
            changed = False
            if "response_format" in kw and (
                "response_format" in msg or "json_object" in msg
                or ("json" in msg and ("400" in msg or "unsupported" in msg or "not supported" in msg))
            ):
                kw.pop("response_format", None)
                changed = True
            if "max_tokens" in kw and (
                "max_completion_tokens" in msg
                or ("max_tokens" in msg and ("unsupported" in msg or "not supported" in msg or "invalid" in msg))
            ):
                kw["max_completion_tokens"] = kw.pop("max_tokens")
                changed = True
            if "temperature" in kw and "temperature" in msg and (
                "unsupported" in msg or "not supported" in msg or "does not support" in msg or "invalid" in msg
            ):
                kw.pop("temperature", None)
                changed = True
            if not changed:
                raise
    if last_exc is not None:
        raise last_exc
    raise RuntimeError("chat completion failed")


def chat(messages: list[dict[str, Any]], *, provider: str | None = None, model: str | None = None,
         temperature: float = 0.2, max_tokens: int = 1600, json_mode: bool = False,
         timeout: float = 60.0, extra: dict[str, Any] | None = None) -> dict[str, Any]:
    """One chat completion.  Never raises: returns {ok, content, error, latency_ms, ...}."""
    started = time.perf_counter()
    try:
        cfg = resolve(provider, model)
    except KeyError as exc:
        return {"ok": False, "content": "", "error": str(exc), "latency_ms": 0, "provider": provider or "", "model": model or ""}
    if not cfg["api_key"] and cfg["id"] not in LOCAL_PROVIDER_IDS:
        return {"ok": False, "content": "", "error": "missing_api_key", "latency_ms": 0,
                "provider": cfg["id"], "model": cfg["model"], "missing_key": True}
    if not cfg["model"]:
        return {"ok": False, "content": "", "error": "missing_model", "latency_ms": 0,
                "provider": cfg["id"], "model": ""}
    kwargs: dict[str, Any] = {
        "model": cfg["model"], "messages": messages, "temperature": temperature, "max_tokens": max_tokens,
    }
    if json_mode:
        kwargs["response_format"] = {"type": "json_object"}
    if extra:
        kwargs.update(extra)
    try:
        client = _client(cfg, timeout=timeout)
        resp = _create_chat_completion(client, kwargs)
        choice = resp.choices[0] if resp.choices else None
        message = getattr(choice, "message", None)
        content = str(getattr(message, "content", "") or "")
        reasoning = str(getattr(message, "reasoning_content", "") or "")
        usage = getattr(resp, "usage", None)
        return {
            "ok": True,
            "content": content,
            "reasoning": reasoning,
            "error": "",
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "provider": cfg["id"],
            "model": str(getattr(resp, "model", "") or cfg["model"]),
            "usage": {
                "prompt_tokens": int(getattr(usage, "prompt_tokens", 0) or 0),
                "completion_tokens": int(getattr(usage, "completion_tokens", 0) or 0),
                "total_tokens": int(getattr(usage, "total_tokens", 0) or 0),
            } if usage else {},
        }
    except Exception as exc:  # noqa: BLE001
        return {
            "ok": False, "content": "", "error": f"{type(exc).__name__}: {str(exc)[:300]}",
            "latency_ms": round((time.perf_counter() - started) * 1000),
            "provider": cfg["id"], "model": cfg["model"],
        }


def test_provider(pid: str, model: str | None = None) -> dict[str, Any]:
    """Minimal live connectivity test for a provider (1 short completion)."""
    res = chat(
        [{"role": "user", "content": "Reply with the single word: ok"}],
        provider=pid, model=model, temperature=0, max_tokens=8, timeout=25.0,
    )
    res["tested"] = True
    if res.get("ok"):
        res["content"] = (res.get("content") or "").strip()[:40]
    return res


def active_status() -> dict[str, Any]:
    with _LOCK:
        data = _load()
    default = data.get("default") or "deepseek"
    entry = _entry(default, (data.get("providers") or {}).get(default))
    return {
        "default": default,
        "model": entry["model"],
        "has_key": entry["has_key"],
        "key_source": entry["key_source"],
        "base_url": entry["base_url"],
        "configured": sum(1 for p in PROVIDERS if _entry(p["id"], (data.get("providers") or {}).get(p["id"]))["has_key"]),
        "total": len(PROVIDERS),
    }
