**`annzarro start --detach` says that the server started only when it did.** It waits until the server answers, two minutes at most. If the
port is taken or the server ends early, the command says why and exits with code 1. Before, it could report a start that had failed.
