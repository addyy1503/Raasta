import os
from sarvamai import SarvamAI

client = SarvamAI(api_subscription_key=os.environ["SARVAM_API_KEY"])

response = client.chat.completions(
    messages=[{"role": "user", "content": "Hello"}],
    model="sarvam-105b",
)

print(response.choices[0].message.content)
