DDD documentation
=================

DDD manages the **global variables** of a component based embedded software project. Every
component declares the variables it produces and consumes in a small json file; DDD checks
that all components agree, generates the c code that allocates the data, and generates the
ASAP2 (a2l) description that measurement and calibration tools read.

.. rubric:: Where to start

Each line is one kind of reader, with the pages that serve them in the order to read them.

* **Describing a component:** :doc:`getting_started`, :doc:`concept`, :doc:`file_formats/index`,
  then :doc:`consistency_checks` for what DDD reports about the result.
* **Wiring DDD into a build:** :doc:`getting_started`, :doc:`templates`,
  :doc:`generated_artefacts`, :doc:`build_integration`, then :doc:`command_line_interface`.
* **Adopting DDD on existing code:** :doc:`adopting`, then :doc:`toolbox` and
  :doc:`build_integration`.
* **Reading the a2l from the calibration side:** :doc:`a2l`, then :doc:`file_formats/index` for
  what a description says about each object, and :doc:`acronyms` for its keywords.
* **Comparing deliveries:** :doc:`comparing_deliveries`, then :doc:`command_line_interface`.
* **Editing in an editor:** :doc:`editor_integration`.
* **Editing in the browser:** :doc:`gui`, then :doc:`gui_security`.
* **Extending DDD with a plugin or a template:** :doc:`plugins`, :doc:`templates`, then
  :doc:`data_dictionary`.
* **Changing DDD itself:** :doc:`developer_documentation`, then :doc:`data_contracts`.

.. toctree::
   :maxdepth: 2
   :caption: Using DDD

   getting_started
   adopting
   concept
   file_formats/index
   consistency_checks
   comparing_deliveries
   plugins
   generated_artefacts
   a2l
   templates
   command_line_interface
   toolbox
   build_integration
   editor_integration
   gui
   gui_security

.. toctree::
   :maxdepth: 2
   :caption: Reference

   data_contracts
   data_dictionary
   developer_documentation
   faq
   acronyms

Indices and tables
==================

* :ref:`genindex`
* :ref:`search`
