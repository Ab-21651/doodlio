"""Doodlio drawing-to-animation pipeline built on Meta's AnimatedDrawings.

Stages (each in its own module so a stage can be swapped or tested alone)::

    ingest -> framing -> meta_segment -> pose -> skeleton -> validation -> bundle -> render

``validation`` is the integration point for the future limb-validation module.
"""
