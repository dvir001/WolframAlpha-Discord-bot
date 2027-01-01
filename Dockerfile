FROM python:3.11-slim

LABEL org.opencontainers.image.source="https://github.com/dvir001/WolframAlpha-Discord-bot"
LABEL org.opencontainers.image.description="WolframAlpha Discord bot"

# Set working directory
WORKDIR /app

# Install dependencies
COPY requirements.txt . 
RUN pip install --no-cache-dir -r requirements.txt

# Copy bot code
COPY wolframbot.py admin.py ./

# Create logs directory
RUN mkdir -p /app/logs

# Run the bot
CMD ["python", "-u", "wolframbot.py"]