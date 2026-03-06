import ollama

response = ollama.chat(
    model='llama3',
    messages=[
        {'role': 'user', 'content': 'Say hello in one line.'}
    ]
)

print(response['message']['content'])