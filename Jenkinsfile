pipeline {
    agent any

    options {
        disableConcurrentBuilds()
        skipDefaultCheckout()
        buildDiscarder(logRotator(numToKeepStr: '10'))
    }

    // Detect new commits on GitHub automatically (polls every ~2 minutes).
    // If Jenkins is reachable from GitHub you can add a webhook and
    // replace/extend this with githubPush().
    triggers {
        pollSCM('H/2 * * * *')
    }

    environment {
        IMAGE_NAME     = 'arduino-iot-dashboard'
        CONTAINER_NAME = 'iot-dashboard'
        HOST_PORT      = '5001'
        APP_PORT       = '5000'
        MQTT_HOST      = '192.168.232.253'
        MQTT_PORT      = '1883'
        PY_IMAGE       = 'python:3.12-slim'
        PY_FILES       = 'config.py payload.py sensor_store.py mqtt_client.py app.py mqtt_investigate.py tests/conftest.py tests/test_payload.py tests/test_sensor_store.py tests/test_mqtt_client.py tests/test_app.py'
    }

    stages {

        stage('Checkout') {
            steps {
                checkout scm
                sh 'git log -1 --pretty=format:"%h %an: %s"'
            }
        }

        stage('Syntax validation') {
            steps {
                sh '''
                    CID=$(docker create -w /app -e PYTHONPYCACHEPREFIX=/tmp/pycache $PY_IMAGE \
                          python -m py_compile $PY_FILES)
                    docker cp "$WORKSPACE/." "$CID:/app"

                    set +e
                    docker start -a "$CID"
                    RC=$?
                    docker rm -f "$CID" >/dev/null
                    exit $RC
                '''
            }
        }

        stage('Automated tests') {
            steps {
                sh '''
                    CID=$(docker create -w /app $PY_IMAGE sh -c '
                        pip install --no-cache-dir -q -r requirements-dev.txt &&
                        python -m pytest -v -p no:cacheprovider --junitxml=/tmp/test-results.xml
                    ')
                    docker cp "$WORKSPACE/." "$CID:/app"

                    set +e
                    docker start -a "$CID"
                    RC=$?
                    docker cp "$CID:/tmp/test-results.xml" "$WORKSPACE/test-results.xml" 2>/dev/null
                    docker rm -f "$CID" >/dev/null
                    exit $RC
                '''
            }
            post {
                always {
                    junit allowEmptyResults: true, testResults: 'test-results.xml'
                }
            }
        }

        stage('Build Docker image') {
            steps {
                sh '''
                    docker build -t $IMAGE_NAME:$BUILD_NUMBER -t $IMAGE_NAME:latest .
                '''
            }
        }

        stage('Deploy') {
            steps {
                sh '''
                    docker rm -f $CONTAINER_NAME || true

                    docker run -d \
                      --name $CONTAINER_NAME \
                      --restart unless-stopped \
                      -p $HOST_PORT:$APP_PORT \
                      -e MQTT_HOST=$MQTT_HOST \
                      -e MQTT_PORT=$MQTT_PORT \
                      -e MQTT_CLIENT_ID=$CONTAINER_NAME-$BUILD_NUMBER \
                      $IMAGE_NAME:$BUILD_NUMBER
                '''
            }
        }

        stage('Verify') {
            steps {
                sh '''
                    sleep 3

                    curl --fail --silent --show-error \
                      --retry 10 --retry-delay 2 --retry-all-errors \
                      --connect-timeout 5 --max-time 10 \
                      http://127.0.0.1:$HOST_PORT/health

                    echo
                    curl --fail --silent --show-error --max-time 10 \
                      http://127.0.0.1:$HOST_PORT/ | grep -q "Arduino IoT Monitoring Dashboard"
                    echo "Dashboard page OK"

                    STATUS=$(curl --fail --silent --max-time 10 http://127.0.0.1:$HOST_PORT/api/status)
                    echo "API status: $STATUS"
                    echo "$STATUS" | grep -q '"mqtt"'

                    # MQTT connection is reported but does not fail the build:
                    # the application must stay available even if the broker is down.
                    for i in 1 2 3 4 5; do
                        if curl --silent http://127.0.0.1:$HOST_PORT/api/status | grep -q '"connected":true'; then
                            echo "MQTT broker connected"
                            break
                        fi
                        sleep 2
                    done
                '''
            }
        }
    }

    post {
        success {
            echo "Application deployed: http://<jenkins-host>:${HOST_PORT}/"
        }

        failure {
            echo 'Pipeline failed. Check console output.'

            sh '''
                docker ps -a --filter name=$CONTAINER_NAME
                docker logs --tail 50 $CONTAINER_NAME || true
            '''
        }

        always {
            sh 'docker image prune -f >/dev/null 2>&1 || true'
        }
    }
}
