FROM ubuntu:22.04 AS build

ENV DEBIAN_FRONTEND=noninteractive
WORKDIR /work

RUN apt-get update \
  && apt-get install -y --no-install-recommends ca-certificates curl bash git openssh-client \
  && apt-get install -y --no-install-recommends openjdk-17-jdk maven \
  && rm -rf /var/lib/apt/lists/*

COPY algorithm/java/ /work/

RUN if [ -f ./mvnw ]; then \
      chmod +x ./mvnw && ./mvnw -Dmaven.test.skip=true -Dmaven.wagon.http.retryHandler.count=5 package; \
    else \
      mvn -Dmaven.test.skip=true -Dmaven.wagon.http.retryHandler.count=5 package; \
    fi

FROM ubuntu:22.04 AS runtime

ENV DEBIAN_FRONTEND=noninteractive
WORKDIR /app

RUN apt-get update \
  && apt-get install -y --no-install-recommends ca-certificates curl bash \
  && apt-get install -y --no-install-recommends openjdk-17-jre-headless \
  && rm -rf /var/lib/apt/lists/*

COPY --from=build /work/target /app/target
COPY docker/java/entrypoint.sh /app/entrypoint.sh

RUN chmod +x /app/entrypoint.sh

EXPOSE 8081
ENTRYPOINT ["/app/entrypoint.sh"]
