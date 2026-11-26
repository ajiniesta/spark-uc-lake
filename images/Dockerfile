# syntax=docker/dockerfile:1.7
FROM apache/zeppelin:0.12.0@sha256:1a55de9293896cc16a398d401d46760277b44489236c8c3f67b87585db3ed25f AS zeppelin
FROM apache/spark:3.5.3-scala2.12-java17-python3-ubuntu@sha256:a1f2c9dcecb36c0f5c342be340b368883cfaa1d7ab23e6e222c8a93157b73a74 AS runtime
USER root
ADD --chmod=0444 --checksum=sha256:088e187da689a347a6a8556dcb22318e3dfcfb995d807f5e2c19b4d0a7ee9499 https://repo.maven.apache.org/maven2/io/delta/delta-spark_2.12/3.2.1/delta-spark_2.12-3.2.1.jar /opt/spark/jars/delta-spark_2.12-3.2.1.jar
ADD --chmod=0444 --checksum=sha256:4dcc179fc4076bda5060a4038f979c53e1f5916cf04971e28f9441db390763c7 https://repo.maven.apache.org/maven2/io/delta/delta-storage/3.2.1/delta-storage-3.2.1.jar /opt/spark/jars/delta-storage-3.2.1.jar
ADD --chmod=0444 --checksum=sha256:f7d0ed41b8f6af7adffe2a0fad78a393934c143174f9d64b4fd8f06a4ef58571 https://repo.maven.apache.org/maven2/io/unitycatalog/unitycatalog-client/0.2.0/unitycatalog-client-0.2.0.jar /opt/spark/jars/unitycatalog-client-0.2.0.jar
ADD --chmod=0444 --checksum=sha256:7151a80ff9ccabc4655db2a65511a52df982115c2d7983de8bcd66b95f84eea8 https://repo.maven.apache.org/maven2/io/unitycatalog/unitycatalog-spark_2.12/0.2.0/unitycatalog-spark_2.12-0.2.0.jar /opt/spark/jars/unitycatalog-spark_2.12-0.2.0.jar
ADD --chmod=0444 --checksum=sha256:bea692716d5b13a187874492045d4aa4d0c8f604ac661ea2366194e8be8785df https://repo.maven.apache.org/maven2/org/openapitools/jackson-databind-nullable/0.2.6/jackson-databind-nullable-0.2.6.jar /opt/spark/jars/jackson-databind-nullable-0.2.6.jar
ADD --chmod=0444 --checksum=sha256:53f9ae03c681a30a50aa17524bd9790ab596b28481858e54efd989a826ed3a4a https://repo.maven.apache.org/maven2/org/apache/hadoop/hadoop-aws/3.3.4/hadoop-aws-3.3.4.jar /opt/spark/jars/hadoop-aws-3.3.4.jar
ADD --chmod=0444 --checksum=sha256:873fe7cf495126619997bec21c44de5d992544aea7e632fdc77adb1a0915bae5 https://repo.maven.apache.org/maven2/com/amazonaws/aws-java-sdk-bundle/1.12.262/aws-java-sdk-bundle-1.12.262.jar /opt/spark/jars/aws-java-sdk-bundle-1.12.262.jar
ADD --chmod=0444 --checksum=sha256:4e7d50a877822ba7561fa6a0109691b30b23a784eba3f3f8fbbf5ea866500786 https://repo.maven.apache.org/maven2/org/wildfly/openssl/wildfly-openssl/1.1.3.Final/wildfly-openssl-1.1.3.Final.jar /opt/spark/jars/wildfly-openssl-1.1.3.Final.jar
RUN test -f /opt/spark/jars/hadoop-client-runtime-3.3.4.jar
ENV ZEPPELIN_HOME=/opt/zeppelin SPARK_HOME=/opt/spark
COPY --from=zeppelin /opt/zeppelin/bin /opt/zeppelin/bin
COPY --from=zeppelin /opt/zeppelin/conf /opt/zeppelin/conf
COPY --from=zeppelin /opt/zeppelin/interpreter/zeppelin-interpreter-shaded-*.jar /opt/zeppelin/interpreter/
COPY --from=zeppelin /opt/zeppelin/interpreter/spark /opt/zeppelin/interpreter/spark
RUN mkdir -p /opt/zeppelin/logs /opt/zeppelin/run /opt/zeppelin/local-repo && chown 185:0 /opt/zeppelin/logs /opt/zeppelin/run /opt/zeppelin/local-repo
USER 185

FROM unitycatalog/unitycatalog:v0.7.0@sha256:cdacdc5e7624795e7b2a18ece0d7357c5a1ec640db17fccb4d0fb208dd0d335b AS catalogo
ADD --chmod=0444 --checksum=sha256:6e0e4cc2d8cae902084f8a2b18728b073a6fd9d1f87c9d8bff8f298c18185b93 https://repo.maven.apache.org/maven2/org/postgresql/postgresql/42.7.13/postgresql-42.7.13.jar /tmp/postgresql-42.7.13.jar
RUN test -s server/target/classpath
