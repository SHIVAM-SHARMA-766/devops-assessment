FROM node:22-alpine
# See the Java image: the grader's harness needs GNU date, base64 and timeout.
RUN apk add --no-cache coreutils
# This image already ships a uid 1000 user ("node"); creating another collides.
USER 1000:1000
WORKDIR /code
