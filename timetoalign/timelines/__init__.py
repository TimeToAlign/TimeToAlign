"""Timeline classes for TimeToAlign!

This module provides the 6 timeline types (3 domains x 2 modalities):

Domains:
- Logical: Symbolic/musical time (beats, quarters, ticks)
- Physical: Acoustic/real time (seconds, samples)
- Graphical: Visual/spatial (pixels, coordinates)

Modalities:
- Continuous: Float or Fraction coordinates
- Discrete: Integer coordinates

Specialized timelines:
- SegmentLine: Timeline with contiguous child segments

Statements (what a bundle, a timeline or a region stands for):
- StatementsMixin: Property–value pairs and their provenance, read side
- MutableStatementsMixin: The same, changed in place (timeline, bundle)
- LIBRARY_AGENT: The agent this library's importers name by default

Package resources (the files a manifest names beside it):
- Resource: One entry of a manifest's ``resources``, a file and its timelines
- Integrity: The digest a resource states of its file's bytes

Structural components:
- Region: Named TimeInterval (not a timeline itself)
- MeasureMap: Immutable printed-order measure structure
- SkeletonTable: The table of an edition's skeleton (by default its parts,
  pages, accolades and measures) and the skeleton timeline it describes
- SkeletonLevel: One level of a skeleton table; DEFAULT_LEVELS are part,
  page, accolade and measure

Metric maps (a timeline's meters, hypermeters, readings and tempo maps):
- MetricMap: One timeline's meters, hypermeters, readings and tempo maps
- MetricDefinition: A meter or a hypermeter, a list of layers bottom-up
- MetricLayer: One layer of a definition, the pulse or a grouping
- DefinitionReference: A use of a named definition with changes
- Reading: One interpreter's array of oscillators
- Oscillator: One use of a meter, a hypermeter or both over a stretch
- MetricAddress: A place named by counts on an oscillator's layers
- TempoMap: A clock on one layer, placing a reading's positions in seconds
- TempoEntry: One statement of a tempo map, a tempo from a place on
- ResolvedReading: A reading placed on the timeline, answering its queries
- metric_map_from_beats: The metric map of a list of beats, each a time and
  its label in its measure
- NoMetricReadingError: A list of beats that has no reading as a metric map
- compare_with_measure_map: The comparison of a reading's measures with the
  timeline's MeasureMap, a MeasureMapCheck of CheckedMeasure and
  UncheckedMeasure entries

Flow:
- FlowMap: One order in which stretches of a root timeline are played
- ResolvedFlowMap: A FlowMap as placed stretches; converts positions both ways
- PlacedChunk, PlacedGap: One stretch or one gap of a resolved FlowMap
- VirtualTimeline: The statement that a map was applied to a timeline
- ComputedFlows: The atomic sections and FlowMaps written from flow control
- StatedFlow: The Regions and the FlowMap written from an order a source states
- Gap: A stretch of a FlowMap in which nothing of the timeline is played

Flow control:
- FlowControlRegistry: The flow-control elements of one timeline
- FlowControlView: Flow-control elements read on one axis, such as a tree's
- FlowControlElement: What the five kinds of element share
- Jump, JumpTarget, Break, SectionBreak, Barline: The five kinds of element
- JumpDestination: One place a Jump may go on at, and when it does
- FlowCondition, DestinationReference, PassesFrom: The conditions of a
  destination and of a Break
- play, atomic_sections: The engine that plays flow control over a length
- FlowResult, FlowFinding, AtomicSection: What the engine returns
- PlayedFlow: The flow a timeline's flow control plays, with its findings

The reading of flow control from measures lives in
``timetoalign.timelines.flow``.

Public API:
- Timeline: Base class
- ContinuousLogicalTimeline, DiscreteLogicalTimeline
- ContinuousPhysicalTimeline, DiscretePhysicalTimeline
- ContinuousGraphicalTimeline, DiscreteGraphicalTimeline
- SegmentLine: Timeline where all children are contiguous
- Region: Named TimeInterval for partitioning
- create_timeline: Factory function for creating timelines from bundles/stores
- get_timeline_class: Factory for getting timeline class by domain/modality
"""

from __future__ import annotations

from timetoalign.core import Gap

from .base import Timeline, UnknownLengthError
from .factory import create_timeline
from .flow import (
    AtomicSection,
    Barline,
    Break,
    ComputedFlows,
    DestinationReference,
    FlowCondition,
    FlowControlElement,
    FlowControlRegistry,
    FlowControlView,
    FlowFinding,
    FlowMap,
    FlowResult,
    Jump,
    JumpDestination,
    JumpTarget,
    PassesFrom,
    PlacedChunk,
    PlacedGap,
    PlayedFlow,
    ResolvedFlowMap,
    SectionBreak,
    StatedFlow,
    VirtualTimeline,
    atomic_sections,
    play,
)
from .groups import TimelineGroup
from .manifest import Integrity, Resource
from .metric import (
    DefinitionReference,
    MetricAddress,
    MetricDefinition,
    MetricLayer,
    MetricMap,
    Oscillator,
    Reading,
    TempoEntry,
    TempoMap,
)
from .metric_beats import NoMetricReadingError, metric_map_from_beats
from .metric_check import (
    CheckedMeasure,
    MeasureMapCheck,
    UncheckedMeasure,
    compare_with_measure_map,
)
from .metric_reading import ResolvedReading
from .regions import Region
from .skeleton import DEFAULT_LEVELS, SkeletonLevel, SkeletonTable
from .statements import LIBRARY_AGENT, MutableStatementsMixin, StatementsMixin
from .structure import MeasureMap
from .types import (
    ContinuousGraphicalTimeline,
    ContinuousLogicalTimeline,
    ContinuousPhysicalTimeline,
    DiscreteGraphicalTimeline,
    DiscreteLogicalTimeline,
    DiscretePhysicalTimeline,
    GraphicalTimeline,
    LogicalTimeline,
    PhysicalTimeline,
    SegmentLine,
    get_timeline_class,
)

__all__ = [
    # Base
    "Timeline",
    "TimelineGroup",
    "UnknownLengthError",
    # Factory
    "create_timeline",
    "get_timeline_class",
    # Domain base classes
    "LogicalTimeline",
    "PhysicalTimeline",
    "GraphicalTimeline",
    # Concrete types (6)
    "ContinuousLogicalTimeline",
    "DiscreteLogicalTimeline",
    "ContinuousPhysicalTimeline",
    "DiscretePhysicalTimeline",
    "ContinuousGraphicalTimeline",
    "DiscreteGraphicalTimeline",
    # Specialized timelines
    "SegmentLine",
    # Statements
    "LIBRARY_AGENT",
    "MutableStatementsMixin",
    "StatementsMixin",
    # Package resources
    "Integrity",
    "Resource",
    # Structural components
    "Region",
    "MeasureMap",
    "SkeletonTable",
    "SkeletonLevel",
    "DEFAULT_LEVELS",
    # Metric maps
    "MetricMap",
    "MetricDefinition",
    "MetricLayer",
    "DefinitionReference",
    "Reading",
    "Oscillator",
    "MetricAddress",
    "TempoMap",
    "TempoEntry",
    "ResolvedReading",
    "metric_map_from_beats",
    "NoMetricReadingError",
    "compare_with_measure_map",
    "MeasureMapCheck",
    "CheckedMeasure",
    "UncheckedMeasure",
    # Flow
    "FlowMap",
    "ResolvedFlowMap",
    "PlacedChunk",
    "PlacedGap",
    "ComputedFlows",
    "StatedFlow",
    "VirtualTimeline",
    "Gap",
    # Flow control
    "FlowControlRegistry",
    "FlowControlView",
    "FlowControlElement",
    "Jump",
    "JumpTarget",
    "Break",
    "SectionBreak",
    "Barline",
    "JumpDestination",
    "FlowCondition",
    "DestinationReference",
    "PassesFrom",
    "play",
    "atomic_sections",
    "FlowResult",
    "FlowFinding",
    "AtomicSection",
    "PlayedFlow",
]
