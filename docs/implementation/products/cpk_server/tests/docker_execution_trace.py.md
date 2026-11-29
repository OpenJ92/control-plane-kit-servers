# Disposable Docker execution observations

During the public image-update and receiver-reintroduction scenarios, each execute request has a sequence number and a hash of its idempotency key. The loopback application records when Operations returns. The client records the elapsed monotonic time, the HTTP or socket outcome, and its real reply-binding verdict. Match the records by hash within the named apply phase. An Operations result may arrive after a client timeout.

The observer runs only on the disposable client's calling thread during apply. It selects the maintained transport and reply validator, leaves their decisions intact, and prints only bounded classifications and times. It never logs response bodies, credentials, headers or raw request keys. The original timeout, assertions, and cleanup govern the run.
