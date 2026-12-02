# F01 process liveness contract

`GET /health` takes no input and returns HTTP 200 with JSON `{"status":"ok"}` once the launched process serves requests. This route performs no downstream calls. The response makes no HomeCare, model or storage readiness claim.

The behavior test asserts exact status and decoded JSON. Startup acceptance also verifies the response on the OS-assigned port logged by the newly launched Uvicorn process.
