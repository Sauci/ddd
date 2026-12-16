# The browser page of ddd gui

The source of the page `ddd gui` serves, a TypeScript and React project. `src` holds the page,
`e2e` the journeys that drive it in a browser, and `screenshots` the picture each of its stories
is compared with.

DDD serves none of these files. It serves the page built from them, out of `src/ddd/gui/static`,
which git does not track.

- [The browser interface][guide] is the guide to using the page.
- [Building the pages][building] and [Checking the pages][checking], in the developer
  documentation, say how to build it and how to test it.

[guide]: https://sauci.github.io/ddd/latest/gui.html
[building]: https://sauci.github.io/ddd/latest/developer_documentation.html#building-the-pages
[checking]: https://sauci.github.io/ddd/latest/developer_documentation.html#checking-the-pages
