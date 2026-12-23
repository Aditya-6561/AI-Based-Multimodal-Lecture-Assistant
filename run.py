from lecture_chain import lecture_chain

youtube_url = input("Enter YouTube URL: ").strip()

print("\nAI-Based Multimodal Lecture Assistant ready!")
print("Type exit to quit.\n")

while True:

    question = input("\nYour question: ").strip()

    if question.lower() == "exit":
        break

    image_path = input("Screenshot path (optional): ").strip().strip('"')

    timestamp = input("Timestamp in seconds (optional): ").strip()

    try:

        response = lecture_chain.invoke(
            {
                "youtube_url": youtube_url,
                "question": question,
                "image_path": image_path or None,
                "timestamp": (float(timestamp) if timestamp else None),
                "session_id": "student_1",
            }
        )

        print("\nRetrieval query:")

        print(response["retrieval_query"])

        print("\nAI-Based Multimodal Lecture Assistant answer:\n")

        print(response["answer"])

    except Exception as e:

        print("\nError:", e)
