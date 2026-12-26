**AnnZarro reads its configuration and saved panel sets, and writes its log, in UTF-8 on every system.** On Windows it took the system's
encoding, so a folder with an accent in its name, written in a configuration file, was not found.
