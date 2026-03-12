# import requests
# import json
# from os import getenv
# from dotenv import load_dotenv

# load_dotenv()  # Load environment variables from .env file

# # First API call with reasoning
# response = requests.post(
#   url="https://openrouter.ai/api/v1/chat/completions",
#   headers={
#     "Authorization": f"Bearer {getenv('OPENROUTER_API_KEY')}",
#     "Content-Type": "application/json",
#   },
#   data=json.dumps({
#     "model": "openai/gpt-5.4",
#     "messages": [
#         {
#           "role": "user",
#           "content": "How many r's are in the word 'strawberry'?"
#         }
#       ],
#     "reasoning": {"enabled": True}
#   })
# )

# # Extract the assistant message with reasoning_details
# response = response.json()
# response = response['choices'][0]['message']
# print(response)

# # Preserve the assistant message with reasoning_details
# messages = [
#   {"role": "user", "content": "How many r's are in the word 'strawberry'?"},
#   {
#     "role": "assistant",
#     "content": response.get('content'),
#     "reasoning_details": response.get('reasoning_details')  # Pass back unmodified
#   },
#   {"role": "user", "content": "Are you sure? Think carefully."}
# ]

# # Second API call - model continues reasoning from where it left off
# response2 = requests.post(
#   url="https://openrouter.ai/api/v1/chat/completions",
#   headers={
#     "Authorization": f"Bearer {getenv('OPENROUTER_API_KEY')}",
#     "Content-Type": "application/json",
#   },
#   data=json.dumps({
#     "model": "openai/gpt-5.4",
#     "messages": messages,  # Includes preserved reasoning_details
#     "reasoning": {"enabled": True}
#   })
# )


from langchain_openai import ChatOpenAI
from os import getenv
from dotenv import load_dotenv

load_dotenv()

llm = ChatOpenAI(
    api_key=getenv("OPENROUTER_API_KEY"),
    base_url="https://openrouter.ai/api/v1",
    model="openai/gpt-5.4",
)

# Example usage
response = llm.invoke("What NFL team won the Super Bowl in the year Justin Bieber was born?")
print(response.content)
