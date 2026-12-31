/* The program a Mac starts the app with: it hands over to the Python inside the bundle, with what it was given itself.

   A script would do the same, but it has no architecture, and macOS takes such an app for one of Intel's: on Apple silicon it asks for Rosetta, or
   runs in translation the app, its browser and whatever the agent starts. Built by build_bundle.py for the processor of the build. */
#include <limits.h>
#include <mach-o/dyld.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <unistd.h>

int main(int argc, char **argv) {
  char said[PATH_MAX], here[PATH_MAX], python[PATH_MAX + 64], app[PATH_MAX + 64];
  uint32_t size = sizeof said;
  if (_NSGetExecutablePath(said, &size) != 0 || realpath(said, here) == NULL) {
    perror("Workroom Agent");
    return 1;
  }
  for (int up = 0; up < 2; up++) { /* .../Contents/MacOS/Workroom Agent -> .../Contents */
    char *end = strrchr(here, '/');
    if (end != NULL) *end = '\0';
  }
  snprintf(python, sizeof python, "%s/Resources/runtime/python/bin/python3", here);
  snprintf(app, sizeof app, "%s/Resources/app/main.py", here);
  char *first[] = {python, ALONE, app};
  int known = sizeof first / sizeof *first;
  char **words = calloc(known + argc, sizeof *words); /* argv[0] gives its place to the closing NULL */
  if (words == NULL) return 1;
  memcpy(words, first, sizeof first);
  memcpy(words + known, argv + 1, (argc - 1) * sizeof *argv);
  execv(python, words);
  perror(python);
  return 1;
}
