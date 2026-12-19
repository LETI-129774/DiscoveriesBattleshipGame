FROM eclipse-temurin:17

WORKDIR /app

COPY target/Battleship-1.0-SNAPSHOT.jar app.jar
COPY target/dependency/ lib/

ENTRYPOINT ["java", "-cp", "app.jar:lib/*", "iscteiul.ista.App"]