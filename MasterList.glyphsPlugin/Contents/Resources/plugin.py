# encoding: utf-8

from __future__ import division, print_function, unicode_literals

import math

import objc
from AppKit import NSColor, NSNotificationCenter, NSImage, NSImageNameComputer
from Foundation import NSAffineTransform, NSObject
from GlyphsApp import Glyphs, DRAWBACKGROUND, UPDATEINTERFACE, WINDOW_MENU
from GlyphsApp.plugins import GeneralPlugin

try:
    import vanilla
except ImportError:
    vanilla = None


class MasterList(GeneralPlugin):
    @objc.python_method
    def settings(self):
        self.name = "Masters List"

    @objc.python_method
    def start(self):
        from AppKit import NSMenuItem

        newMenuItem = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            self.name, self.showWindow_, ""
        )
        newMenuItem.setTarget_(self)
        Glyphs.menu[WINDOW_MENU].append(newMenuItem)

        self.w = None
        self._updatingSelection = False
        self._callbackRegistered = False
        self._step = 1
        self._groupAxisName = None
        self._groupButtonItems = None
        self._rowToMaster = []
        self._listDelegate = None
        self._benchmarkID = None
        self._slant = 0.0

    # --- Menu action -----------------------------------------------------

    def showWindow_(self, sender):
        if vanilla is None:
            print(
                "MasterList: the vanilla module is required. "
                "Install it via Window > Plugin Manager > Modules."
            )
            return
        if self.w is None:
            self._buildPanel()
            self._subscribe()
            self._reload()
            self._syncSelectionFromFont()
            self.w.open()
        elif self.w.isVisible():
            self.w.hide()
        else:
            self._reload()
            self._syncSelectionFromFont()
            self.w.show()

    # --- UI construction -------------------------------------------------

    @objc.python_method
    def _buildPanel(self):
        from AppKit import NSMenu, NSMenuItem

        self.w = vanilla.FloatingWindow((420, 360), "Masters List")
        panel = self.w.getNSWindow()
        panel.setBecomesKeyOnlyIfNeeded_(True)
        panel.setHidesOnDeactivate_(True)

        self.w.prevButton = vanilla.Button(
            "auto", "←", callback=self.previousMasterCallback
        )
        self.w.nextButton = vanilla.Button(
            "auto", "→", callback=self.nextMasterCallback
        )
        self.w.slantLabel = vanilla.TextBox("auto", "∠")
        self.w.slantField = vanilla.EditText(
            "auto",
            "%g" % self._slant,
            callback=self.slantFieldCallback,
            continuous=False,
        )
        self.w.slantField.getNSTextField().setAlignment_(1)
        self.w.slantField.enable(False)
        self.w.stepLabel = vanilla.TextBox("auto", "🪜")
        self.w.stepField = vanilla.EditText(
            "auto",
            "%d" % self._step,
            callback=self.stepFieldCallback,
            continuous=False,
        )
        self.w.stepField.getNSTextField().setAlignment_(1)  # NSTextAlignmentCenter
        self.w.stepper = vanilla.Stepper(
            "auto",
            value=self._step,
            minValue=1,
            maxValue=999,
            increment=1,
            callback=self.stepperCallback,
        )
        self.w.groupButton = vanilla.PopUpButton(
            "auto",
            ["None"],
            callback=self.groupButtonCallback,
        )
        # the cache must match the fresh popup, or _updateGroupButton
        # will skip repopulating it after a close/reopen
        self._groupButtonItems = None

        columnDescriptions = [
            dict(
                title="",
                key="compat",
                editable=False,
                width=22,
                minWidth=22,
                maxWidth=30,
            ),
            dict(
                title="Name",
                key="name",
                editable=False,
                width=100,
                minWidth=80,
                maxWidth=600,
            ),
            dict(
                title="Axes",
                key="axes",
                editable=False,
                width=100,
                minWidth=40,
                maxWidth=600,
            ),
            dict(
                title="Diff",
                key="diff",
                editable=False,
                width=100,
                minWidth=40,
                maxWidth=600,
            ),
        ]
        self.w.list = vanilla.List(
            "auto",
            [],
            columnDescriptions=columnDescriptions,
            selectionCallback=self.listSelectionCallback,
            doubleClickCallback=self.listDoubleClickCallback,
            allowsMultipleSelection=False,
            allowsEmptySelection=True,
            allowsSorting=False,
            autohidesScrollers=True,
            rowHeight=21.0,
        )
        # Name takes all slack; compat/Axes keep their width (user-resizable)
        tableView = self.w.list.getNSTableView()
        tableView.setColumnAutoresizingStyle_(1)  # NSTableViewUniformColumnAutoresizingStyle
        for column in tableView.tableColumns():
            column.setResizingMask_(3 if column.identifier() == "name" else 2)  # user|auto vs user only

        menu = NSMenu.alloc().initWithTitle_("")
        menuItem = NSMenuItem.alloc().initWithTitle_action_keyEquivalent_(
            "Toggle Benchmark Master", self.toggleBenchmark_, ""
        )
        menuItem.setTarget_(self)
        menu.addItem_(menuItem)
        tableView.setMenu_(menu)

        self._listDelegate = _MasterListDelegate.alloc().initWithPlugin_(self)
        self.w.list.getNSTableView().setDelegate_(self._listDelegate)
        self.w.list.getNSTableView().setFloatsGroupRows_(True)

        rules = [
            "H:|-margin-[prevButton]-gap-[nextButton]"
            "-(>=gap)-[slantLabel]-gap-[slantField(==44)]"
            "-gap-[stepLabel]-gap-[stepField(==44)]-gap-[stepper]-gap-[groupButton]-margin-|",
            "H:|[list]|",
            "V:|-margin-[prevButton]-margin-[list]|",
            "V:|-margin-[nextButton]",
            "V:|-labelPad-[slantLabel]",
            "V:|-margin-[slantField]",
            "V:|-labelPad-[stepLabel]",
            "V:|-margin-[stepField]",
            "V:|-margin-[stepper]",
            "V:|-margin-[groupButton]",
        ]
        metrics = {"margin": 8, "gap": 4, "labelPad": 10}
        self.w.addAutoPosSizeRules(rules, metrics)

        # open as narrow as the toolbar row allows, and no narrower
        width = panel.contentView().fittingSize().width
        if width > 100:
            panel.setContentMinSize_((width, 160))
            self.w.resize(width, 360)

        self.w.bind("close", self.windowClosedCallback)

    # --- Notification subscription --------------------------------------

    @objc.python_method
    def _subscribe(self):
        if self._callbackRegistered:
            return
        Glyphs.addCallback(self.updateInterface_, UPDATEINTERFACE)
        Glyphs.addCallback(self.drawBackground, DRAWBACKGROUND)
        nc = NSNotificationCenter.defaultCenter()
        nc.addObserver_selector_name_object_(
            self, self.documentChanged_, "GSDocumentActivateNotification", None
        )
        nc.addObserver_selector_name_object_(
            self, self.documentChanged_, "GSDocumentWasSavedSuccessfully", None
        )
        nc.addObserver_selector_name_object_(
            self, self.documentChanged_, "NSWindowDidBecomeKeyNotification", None
        )
        self._callbackRegistered = True

    @objc.python_method
    def _unsubscribe(self):
        if not self._callbackRegistered:
            return
        for callback in (self.updateInterface_, self.drawBackground):
            try:
                Glyphs.removeCallback(callback)
            except Exception:
                pass
        NSNotificationCenter.defaultCenter().removeObserver_(self)
        self._callbackRegistered = False

    def updateInterface_(self, sender):
        self._reload()
        self._syncSelectionFromFont()

    def documentChanged_(self, notification):
        self._reload()
        self._syncSelectionFromFont()

    @objc.python_method
    def windowClosedCallback(self, sender):
        self._unsubscribe()
        self.w = None
        self._listDelegate = None

    # --- Data helpers ----------------------------------------------------

    @objc.python_method
    def _currentFont(self):
        try:
            return Glyphs.font
        except Exception:
            return None

    @objc.python_method
    def _masters(self):
        font = self._currentFont()
        if font is None:
            return []
        try:
            return list(font.masters)
        except Exception:
            return []

    @objc.python_method
    def _axesString(self, font, master):
        try:
            axes = font.axes
        except Exception:
            axes = None
        if not axes:
            return ""
        try:
            values = list(master.axes)
        except Exception:
            values = []
        parts = []
        for i, axis in enumerate(axes):
            if i >= len(values):
                break
            try:
                tag = axis.axisTag
            except Exception:
                tag = "axis%d" % i
            value = values[i]
            if isinstance(value, float) and value.is_integer():
                value = int(value)
            parts.append("%s %s" % (tag, value))
        return ", ".join(parts)

    @objc.python_method
    def _activeGlyph(self):
        font = self._currentFont()
        if font is None:
            return None
        try:
            layer = font.selectedLayers[0] if font.selectedLayers else None
        except Exception:
            layer = None
        if layer is None:
            return None
        try:
            return layer.parent
        except Exception:
            return None

    @objc.python_method
    def _compareString(self, layer):
        if layer is None:
            return None
        try:
            return layer.compareString()
        except Exception:
            pass
        try:
            return layer.compareString
        except Exception:
            return None

    @objc.python_method
    def _benchmarkIndex(self, font, masters):
        """Benchmark master index, falling back to the active one.

        Returns (index, isExplicit).
        """
        if self._benchmarkID is not None:
            for i, master in enumerate(masters):
                try:
                    if master.id == self._benchmarkID:
                        return i, True
                except Exception:
                    pass
        try:
            return int(font.masterIndex), False
        except Exception:
            return 0, False

    @objc.python_method
    def _layerSignature(self, layer):
        """(nodeCounts, componentNames, anchorNames)."""
        try:
            paths = list(layer.paths)
        except Exception:
            paths = []
        try:
            components = [str(c.componentName) for c in layer.components]
        except Exception:
            components = []
        try:
            anchors = sorted(str(a.name) for a in layer.anchors)
        except Exception:
            anchors = []
        nodeCounts = []
        for path in paths:
            try:
                nodeCounts.append(len(list(path.nodes)))
            except Exception:
                nodeCounts.append(0)
        return nodeCounts, components, anchors

    @objc.python_method
    def _diffFlags(self, benchmarkLayer, layer):
        """What differs between two layers, as short labels."""
        bench = self._layerSignature(benchmarkLayer)
        this = self._layerSignature(layer)
        flags = []
        if bench[0] != this[0]:
            flags.append("nodes")
        if bench[1] != this[1]:
            flags.append("components")
        if bench[2] != this[2]:
            flags.append("anchors")
        return flags

    @objc.python_method
    def _compatFor(self, glyph, masters, benchmarkIndex, explicit, masterIndex):
        """Returns (symbol, diffString) for one master row."""
        if glyph is None:
            return "—", ""
        if not (0 <= masterIndex < len(masters)):
            return "—", ""
        if not (0 <= benchmarkIndex < len(masters)):
            return "—", ""
        if masterIndex == benchmarkIndex:
            return ("⭐" if explicit else "🔘"), ""
        try:
            benchmarkLayer = glyph.layers[masters[benchmarkIndex].id]
            layer = glyph.layers[masters[masterIndex].id]
        except Exception:
            return "—", ""
        if benchmarkLayer is None or layer is None:
            return "—", ""
        flags = self._diffFlags(benchmarkLayer, layer)
        benchmarkCS = self._compareString(benchmarkLayer)
        thisCS = self._compareString(layer)
        if benchmarkCS is None or thisCS is None:
            compatible = not flags
        else:
            compatible = benchmarkCS == thisCS
        return ("🟢" if compatible else "🔴"), ", ".join(flags)

    @objc.python_method
    def _toggleBenchmarkAtRow(self, row):
        if not (0 <= row < len(self._rowToMaster)):
            return
        masterIndex = self._rowToMaster[row]
        masters = self._masters()
        if masterIndex is None or not (0 <= masterIndex < len(masters)):
            return
        try:
            masterID = masters[masterIndex].id
        except Exception:
            return
        self._benchmarkID = None if self._benchmarkID == masterID else masterID
        self._reload()
        self._syncSelectionFromFont()

    def toggleBenchmark_(self, sender):
        if self.w is None:
            return
        self._toggleBenchmarkAtRow(self.w.list.getNSTableView().clickedRow())

    @objc.python_method
    def listDoubleClickCallback(self, sender):
        selection = sender.getSelection()
        if selection:
            self._toggleBenchmarkAtRow(selection[0])

    @objc.python_method
    def _axisNames(self):
        font = self._currentFont()
        if font is None:
            return []
        try:
            axes = font.axes
        except Exception:
            return []
        names = []
        for i, axis in enumerate(axes):
            try:
                names.append(str(axis.axisTag))
            except Exception:
                names.append("Axis %d" % (i + 1))
        return names

    @objc.python_method
    def _groupAxisIndex(self):
        if self._groupAxisName is None:
            return None
        names = self._axisNames()
        if self._groupAxisName in names:
            return names.index(self._groupAxisName)
        return None

    @objc.python_method
    def _axisValue(self, master, axisIndex):
        try:
            return list(master.axes)[axisIndex]
        except Exception:
            return None

    @objc.python_method
    def _listRows(self):
        """Returns (items, rowToMaster). Header rows map to None."""
        font = self._currentFont()
        if font is None:
            return [dict(name="No font open", axes="", compat="", diff="")], [None]
        masters = self._masters()
        glyph = self._activeGlyph()
        benchmarkIndex, explicit = self._benchmarkIndex(font, masters)
        entries = []
        for i, master in enumerate(masters):
            try:
                name = master.name or ""
            except Exception:
                name = ""
            symbol, diff = self._compatFor(
                glyph, masters, benchmarkIndex, explicit, i
            )
            entries.append(
                (
                    i,
                    dict(
                        name=name,
                        axes=self._axesString(font, master),
                        compat=symbol,
                        diff=diff,
                    ),
                )
            )
        axisIndex = self._groupAxisIndex()
        if axisIndex is None:
            return [item for _, item in entries], [i for i, _ in entries]
        groups = {}
        for i, item in entries:
            value = self._axisValue(masters[i], axisIndex)
            groups.setdefault(value, []).append((i, item))
        items = []
        rowToMaster = []
        for value in sorted(groups, key=lambda v: (v is None, v or 0)):
            display = value
            if isinstance(display, float) and display.is_integer():
                display = int(display)
            header = "%s %s" % (
                self._groupAxisName,
                "—" if display is None else display,
            )
            items.append(dict(name=header, axes="", compat="", diff=""))
            rowToMaster.append(None)
            for i, item in groups[value]:
                items.append(item)
                rowToMaster.append(i)
        return items, rowToMaster

    @objc.python_method
    def _updateGroupButton(self):
        names = self._axisNames()
        buttonItems = ["None"] + names
        if buttonItems == self._groupButtonItems:
            return
        self._groupButtonItems = buttonItems
        self.w.groupButton.setItems(buttonItems)
        if self._groupAxisName in names:
            self.w.groupButton.set(names.index(self._groupAxisName) + 1)
        else:
            self._groupAxisName = None
            self.w.groupButton.set(0)

    @objc.python_method
    def _reload(self):
        if self.w is None:
            return
        self._updateGroupButton()
        self.w.slantField.enable(self._benchmarkID is not None)
        items, self._rowToMaster = self._listRows()
        self._updatingSelection = True
        try:
            self.w.list.set(items)
        finally:
            self._updatingSelection = False

    @objc.python_method
    def _syncSelectionFromFont(self):
        if self.w is None:
            return
        font = self._currentFont()
        selection = []
        if font is not None:
            try:
                index = int(font.masterIndex)
            except Exception:
                index = -1
            if index in self._rowToMaster:
                selection = [self._rowToMaster.index(index)]
        self._updatingSelection = True
        try:
            self.w.list.setSelection(selection)
            if selection:
                self.w.list.scrollToSelection()
        finally:
            self._updatingSelection = False

    @objc.python_method
    def _selectMasterAtIndex(self, row):
        if self._updatingSelection:
            return
        font = self._currentFont()
        if font is None:
            return
        masters = self._masters()
        if not (0 <= row < len(masters)):
            return
        try:
            if int(font.masterIndex) == row:
                return
            font.masterIndex = row
        except Exception:
            pass

    @objc.python_method
    def listSelectionCallback(self, sender):
        if self._updatingSelection:
            return
        selection = sender.getSelection()
        if not selection:
            return
        row = selection[0]
        masterIndex = None
        if 0 <= row < len(self._rowToMaster):
            masterIndex = self._rowToMaster[row]
        if masterIndex is None:
            # header (or placeholder) row: bounce selection back to the master
            self._syncSelectionFromFont()
            return
        self._selectMasterAtIndex(masterIndex)
        self._reload()
        self._syncSelectionFromFont()

    @objc.python_method
    def groupButtonCallback(self, sender):
        names = self._axisNames()
        index = sender.get()
        if 1 <= index <= len(names):
            self._groupAxisName = names[index - 1]
        else:
            self._groupAxisName = None
        self._reload()
        self._syncSelectionFromFont()

    # --- Stepper / Prev / Next actions ----------------------------------

    @objc.python_method
    def _stepMaster(self, direction):
        font = self._currentFont()
        if font is None:
            return
        masters = self._masters()
        if not masters:
            return
        # master indices in visual list order (grouped or flat), headers skipped
        order = [i for i in self._rowToMaster if i is not None]
        if not order:
            order = list(range(len(masters)))
        try:
            current = int(font.masterIndex)
        except Exception:
            current = 0
        try:
            position = order.index(current)
        except ValueError:
            position = 0
        step = max(1, int(self._step)) * direction
        position = (position + step) % len(order)
        target = order[position]
        if target == current:
            return
        self._selectMasterAtIndex(target)
        self._reload()
        self._syncSelectionFromFont()

    @objc.python_method
    def previousMasterCallback(self, sender):
        self._stepMaster(-1)

    @objc.python_method
    def nextMasterCallback(self, sender):
        self._stepMaster(1)

    @objc.python_method
    def stepperCallback(self, sender):
        value = max(1, int(sender.get()))
        self._step = value
        self.w.stepField.set("%d" % value)

    @objc.python_method
    def stepFieldCallback(self, sender):
        try:
            value = int(sender.get())
        except (TypeError, ValueError):
            value = self._step
        value = max(1, value)
        self._step = value
        sender.set("%d" % value)
        self.w.stepper.set(value)

    @objc.python_method
    def slantFieldCallback(self, sender):
        try:
            value = float(sender.get())
        except (TypeError, ValueError):
            value = self._slant
        value = max(-45.0, min(45.0, value))
        self._slant = value
        sender.set("%g" % value)
        try:
            Glyphs.redraw()
        except Exception:
            pass

    # --- Benchmark preview in the edit view background ------------------

    @objc.python_method
    def drawBackground(self, layer, info):
        if self._benchmarkID is None or layer is None:
            return
        try:
            benchmarkLayer = layer.parent.layers[self._benchmarkID]
            path = benchmarkLayer.completeBezierPath
        except Exception:
            return
        if path is None:
            return
        path = path.copy()
        if self._slant:
            transform = NSAffineTransform.transform()
            transform.shearXBy_atCenter_(
                math.tan(math.radians(self._slant)), benchmarkLayer.slantHeight()
            )
            path.transformUsingAffineTransform_(transform)
        NSColor.colorWithCalibratedRed_green_blue_alpha_(0.0, 0.45, 1.0, 0.25).set()
        path.fill()

    # --- Standard plugin shims ------------------------------------------

    @objc.python_method
    def __file__(self):
        """Please leave this method unchanged"""
        return __file__

    def _sortID(self):
        return 0

    def setSortID_(self, value):
        pass

    def sortID(self):
        return 0

    def __del__(self):
        try:
            self._unsubscribe()
        except Exception:
            pass


# ----------------------------------------------------------------------
# Table delegate (group-row separators, selection gating)
# ----------------------------------------------------------------------


class _MasterListDelegate(NSObject):
    def initWithPlugin_(self, plugin):
        self = objc.super(_MasterListDelegate, self).init()
        if self is None:
            return None
        self.plugin = plugin
        return self

    def tableView_isGroupRow_(self, tableView, row):
        if self.plugin._currentFont() is None:
            return False
        rowToMaster = self.plugin._rowToMaster
        return 0 <= row < len(rowToMaster) and rowToMaster[row] is None

    def tableView_shouldSelectRow_(self, tableView, row):
        if self.plugin._currentFont() is None:
            return False
        rowToMaster = self.plugin._rowToMaster
        return 0 <= row < len(rowToMaster) and rowToMaster[row] is not None
