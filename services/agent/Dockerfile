FROM eclipse-temurin:25-jre-noble@sha256:e7c82c0971967388515e64f063e4dd5a162c5250991ba514a3f33d2146037185
WORKDIR /app
COPY --chown=10001:10001 target/agent.jar /app/agent.jar
USER 10001:10001
EXPOSE 8080
ENTRYPOINT ["java", "-jar", "/app/agent.jar"]
