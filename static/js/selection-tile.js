import { Config } from './config.js';
import { Policy } from './policy.js';
import { panelTypeFromTileId } from './utils/deeplink.js';
import { DataManager } from './data-manager.js';
import { colourKind } from './utils/memory-guard.js';
import { newPanelCheck, refusalText, freshProbes, bindingLabel, MEMORY_EVENT } from './utils/memory-guard-ui.js';
import { lastSessionElement } from './utils/last-session-card.js';
import { createLoadActions, createDatasetBadge, createStyleBadge } from './panelset-load-ui.js';
import { notify } from './utils/notify.js';
import { panelSetDayText } from './utils/panelset-date.js';
import { onDefault } from './utils/session-style.js';
import { keptInUse, usersOf } from './utils/panel-references.js';
import { deleteInUseText } from './utils/panel-users.js';
import { escapeHtml } from './utils/escape-html.js';

export class SelectionTile {
    /**
     * Create a new SelectionTile.
     *
     * @param {object} options - Dependencies and configuration for the tile.
     * @param {HTMLElement} options.container - Where the tile is appended. For variant "pane", this should be the pane element.
     * @param {string} [options.variant="welcome"] - "welcome" (base tile) or "pane" (normal selection tile).
     * @param {boolean} [options.showSessions=true] - Whether to include the sessions section (only used for "welcome").
     * @param {Map} options.panels - Map of all panels.
     * @param {Set} options.activePanels - Set of active panel objects.
     * @param {object} options.layoutManager - Object with methods to create panels (and optionally close a pane).
     * @param {Function} options.createPanel - Function to create a panel.
     * @param {Map} options.panelsByType - Map grouping panels by type.
     * @param {Function} options.generateUniqueName - Function to generate a unique panel title.
     * @param {object} options.sessionManager - Object with listSessions and loadSession methods.
     */
    constructor(options) {
      Object.assign(this, {
        container: null,
        variant: "welcome",
        showSessions: true,
        panels: new Map(),
        activePanels: new Set(),
        layoutManager: null,
        createPanel: null,
        panelsByType: new Map(),
        generateUniqueName: null,
        sessionManager: null,
      }, options);
  
      // Unique ID for this instance
      this.selectionId = Date.now();
      this.tileSelector = this._createTileSelectorElement();
      this.container.appendChild(this.tileSelector);
      
      // Store reference to this instance on the DOM element for easy access
      this.tileSelector._selectionTileInstance = this;
  
      // Initialize sections that are common to both variants.
      this._initPanelTypeGrid();
      this._initSourcePanelGrid();
      if (this.variant === "welcome") this._initOpenDataset();
      if (this.variant === "welcome" && this.showSessions) {
        this._initSessionsList();
      }
      this._attachCloseButton();
      this._watchMemory();
    }

    // --- Open a dataset (only while no dataset is open) ---
    /**
     * The welcome screen offers the dataset first when none is open: the datasets this user opened
     * last (up to five), Browse datasets..., and in the desktop app Open file or folder... (the
     * app's own dialog, `window.api.openDatasetDialog`, when it has one). The page's entry points
     * are `window.annzarro` (main.js).
     */
    _initOpenDataset() {
      const host = this.tileSelector.querySelector('.selection-sections');
      const app = window.annzarro;
      if (!host || !app || !app.getDataset) return;
      const none = () => ['none', 'nodata', 'unavailable'].includes(app.getDataset().status);
      let section = null;
      const build = () => {
        const node = document.createElement('div');
        node.className = 'selection-section welcome-open-dataset';
        node.innerHTML = `
          <h3>Open a dataset</h3>
          <div class="welcome-recents"></div>
          <div class="welcome-open-actions">
            <button type="button" class="btn btn-primary btn-sm welcome-browse"><i class="fas fa-database" aria-hidden="true"></i> Browse datasets&hellip;</button>
            <button type="button" class="btn btn-outline-secondary btn-sm welcome-native" hidden><i class="fas fa-folder-open" aria-hidden="true"></i> Open file or folder&hellip;</button>
          </div>`;
        node.querySelector('.welcome-browse').addEventListener('click', () => app.openBrowser({ browse: true }));
        const native = node.querySelector('.welcome-native');
        if (window.api && typeof window.api.openDatasetDialog === 'function') {
          // one dialog for a file or a folder on macOS, one button per kind elsewhere
          const kinds = window.api.platform === 'darwin' ? [undefined] : ['h5ad', 'zarr'];
          const labels = { h5ad: 'Open .h5ad File\u2026', zarr: 'Open .zarr Folder\u2026' };
          kinds.forEach((kind, i) => {
            const b = i === 0 ? native : native.cloneNode(true);
            if (kind) b.lastChild.textContent = ' ' + labels[kind];
            b.hidden = false;
            b.addEventListener('click', async () => {
              const picked = await window.api.openDatasetDialog(kind);
              const path = typeof picked === 'string' ? picked : picked && picked.path;
              if (path) app.openDataset(path);
            });
            if (i > 0) native.after(b);
          });
        }
        host.insertBefore(node, host.firstChild);
        return node;
      };
      // Every change of the state fills the section again, each with a lookup of its own; an answer is shown only if no
      // newer fill has started since (a slow, older answer must not replace a newer one).
      let latest = 0;
      const fill = async () => {
        const mine = ++latest;
        if (!none()) {
          if (section) { section.remove(); section = null; }
          return;
        }
        if (!section) section = build();
        section.dataset.recents = 'loading';
        if (!app.recentDatasets) { section.dataset.recents = 'ready'; return; }
        let entries;
        try { entries = await app.recentDatasets(5); } catch { entries = []; }
        if (!section || mine !== latest) return;
        const list = section.querySelector('.welcome-recents');
        list.textContent = '';
        section.dataset.recents = 'ready';
        if (!entries.length) return;
        const table = document.createElement('table');
        table.className = 'table table-sm welcome-recents-table';
        const caption = document.createElement('caption');
        caption.className = 'visually-hidden';
        caption.textContent = 'Recently opened datasets';
        table.appendChild(caption);
        for (const entry of entries) {
          const row = table.insertRow();
          const cell = row.insertCell();
          const open = document.createElement('button');
          open.type = 'button';
          open.className = 'btn btn-link btn-sm welcome-recent';
          open.textContent = entry.rel_path || entry.name || entry.path;
          open.title = entry.path;
          if (entry.error) { open.disabled = true; open.title = `${entry.path}: ${entry.error}`; }
          open.addEventListener('click', () => app.openDataset(entry.path));
          cell.appendChild(open);
          const counts = row.insertCell();
          counts.className = 'text-muted small';
          counts.textContent = Number.isFinite(entry.cells) ? `${entry.cells.toLocaleString('en-US')} cells` : (entry.error || '');
        }
        list.appendChild(table);
      };
      fill();
      // the section follows the dataset: it goes when one opens and comes back when none is
      const sync = () => {
        if (!this.tileSelector.isConnected) { document.removeEventListener('datasetState', sync); return; }
        fill();
      };
      document.addEventListener('datasetState', sync);
    }

    // --- Browser memory ---
    /**
     * Plot tiles that would not fit in the browser's memory next to the open
     * panels (utils/memory-guard-ui.js) are disabled, with why and what
     * helps; they come back when a panel is closed or the subset shrinks.
     */
    _watchMemory() {
      // a refused tile takes no click (its delete button still works); it is
      // asked again first, without the probe's kept answers: what a closed
      // plot held may have been freed since
      this.tileSelector.addEventListener('click', (e) => {
        const blocked = e.target.closest && e.target.closest('.memory-blocked');
        if (blocked && !e.target.closest('.delete-panel-btn')) {
          freshProbes();
          this._applyMemoryState();
          if (!blocked.classList.contains('memory-blocked')) return;
          e.stopPropagation();
          e.preventDefault();
        }
      }, true);
      const refresh = () => {
        if (!this.tileSelector.isConnected) {
          document.removeEventListener(MEMORY_EVENT, refresh);
          return;
        }
        this._applyMemoryState();
      };
      document.addEventListener(MEMORY_EVENT, refresh);
      this._applyMemoryState();
    }

    /** The check for a plot of `type` with `config` (null: a new one) at the current cell count. */
    _memoryCheck(type, config) {
      if (type !== 'cell-plot' && type !== 'gene-plot') return null;
      if (!DataManager.getCurrentDataset || !DataManager.getCurrentDataset()) return null;
      const n = ((type === 'gene-plot' ? DataManager.getGenes() : DataManager.getCells()) || []).length;
      if (!n) return null;
      const threshold = Config.DEFAULTS.LARGE_PLOT_POINTS;
      const large = type === 'cell-plot' && n > threshold && !(config && config.z);
      return newPanelCheck(type, { n, large, colour: config ? colourKind(config, null) : 'numeric', threeD: !!(config && config.z) });
    }

    _applyMemoryState() {
      const mark = (option, result, verb) => {
        const blocked = !!result && result.verdict === 'block';
        option.classList.toggle('memory-blocked', blocked);
        option.setAttribute('aria-disabled', blocked ? 'true' : 'false');
        let note = option.querySelector('.memory-note');
        if (blocked) {
          option.title = refusalText(result, `Close a plot, or show fewer cells (a smaller subset), to ${verb} it.`);
          if (!note) {
            note = document.createElement('div');
            note.className = 'memory-note';
            option.appendChild(note);
          }
          // the ceiling that binds, so a report names the check
          note.textContent = (result.binding === 'contexts' ? 'Too many WebGL canvases' : `Not enough ${bindingLabel(result.binding)}`)
            + (result.learned ? ' (extra margin after a crash)' : '');
        } else {
          if (note) note.remove();
          option.removeAttribute('title');
        }
      };
      try {
        this.tileSelector.querySelectorAll('.panel-type-option').forEach(option => {
          mark(option, this._memoryCheck(option.dataset.type, null), 'open');
        });
        this.tileSelector.querySelectorAll('.source-panel-option').forEach(option => {
          const panel = this.panels.get(option.dataset.id);
          if (!panel || !panel.getType) return;
          const verb = this.activePanels.has(panel) ? 'duplicate' : 'reopen';
          mark(option, this._memoryCheck(panel.getType(), panel.getConfig ? panel.getConfig() : null), verb);
        });
      } catch (error) {
        // the guard must never be why a panel cannot be opened
        console.warn('Browser memory check of the panel tiles failed', error);
      }
    }
  
    // --- HTML Generation depending on variant ---
    _getTileSelectorHtml() {
      if (this.variant === "welcome") {
        return `
          <div class="tile-selection-container">
            <div class="tile-selection-header">
              <h2>Welcome to AnnZarro</h2>
              <p>Get started by choosing a panel type</p>
              <button class="tile-close-btn" id="close-selection-${this.selectionId}" title="Close">×</button>
            </div>
            <div class="selection-sections">
              <div class="selection-section">
                <h3>Create New Panel</h3>
                <div class="tile-selection-grid" id="panel-type-grid-${this.selectionId}"></div>
              </div>
              <div class="selection-section" id="clone-panel-section-${this.selectionId}" style="display: none;">
                <div class="section-header" style="position: relative; text-align: center; margin-bottom: 10px;">
                  <h3 style="margin: 0; display: inline-block;">Duplicate or Reopen Panel</h3>
                  <button class="btn btn-sm btn-outline-danger clear-closed-panels-btn" id="clear-closed-panels-${this.selectionId}" style="font-size: 0.8rem; padding: 2px 8px; position: absolute; right: 0; top: 0;">
                    <i class="fas fa-trash-alt"></i> Clear closed panels
                  </button>
                </div>
                <div class="source-selection-grid" id="source-panel-grid-${this.selectionId}"></div>
              </div>
              ${this.showSessions ? `
              <div class="selection-section" id="selection-section-${this.selectionId}">
                <h3>Load Saved Panel Set</h3>
                <div class="sessions-list" id="sessions-list-${this.selectionId}"></div>
              </div>
              ` : ''}
            </div>
          </div>
        `;
      } else if (this.variant === "pane") {
        return `
          <div class="tile-selection-container">
            <div class="tile-selection-header">
              <h2>Add New Panel</h2>
              <p>Choose a panel type</p>
              <button class="tile-close-btn" id="close-selection-${this.selectionId}" title="Close">×</button>
            </div>
            <div class="selection-sections">
              <div class="selection-section">
                <h3>Create New Panel</h3>
                <div class="tile-selection-grid" id="panel-type-grid-${this.selectionId}"></div>
              </div>
              <div class="selection-section">
                <div class="section-header" style="position: relative; text-align: center; margin-bottom: 10px;">
                  <h3 style="margin: 0; display: inline-block;">Duplicate or Reopen Panel</h3>
                  <button class="btn btn-sm btn-outline-danger clear-closed-panels-btn" id="clear-closed-panels-pane-${this.selectionId}" style="font-size: 0.8rem; padding: 2px 8px; position: absolute; right: 0; top: 0;">
                    <i class="fas fa-trash-alt"></i> Clear closed panels
                  </button>
                </div>
                <div class="source-selection-grid" id="source-panel-grid-${this.selectionId}"></div>
              </div>
            </div>
          </div>
        `;
      }
    }
  
    _createTileSelectorElement() {
      const el = document.createElement('div');
      el.className = 'tile-selector';
      el.dataset.tileId = 'base-selection-' + Date.now();
      el.dataset.isSelectionTile = 'true';
      if (this.variant === "welcome") {
        el.dataset.isBottomSelector = 'true';
      }
      el.innerHTML = this._getTileSelectorHtml();
      return el;
    }
  
    // --- Panel Types Section ---
    get panelTypes() {
      // The administrator's policy decides (panel.<type>.enabled): the server has already folded the
      // operator's ui.enabled_panel_types list into it, and a type switched on by its own key stays offered.
      // Only a server without a policy falls back to the list.
      const allowed = Config.PANEL_TYPES.filter(panel => Policy.panelEnabled(panel.type));
      const enabledTypes = Config.DEFAULTS.ENABLED_PANEL_TYPES || [];
      if (Policy.isAvailable() || !enabledTypes.length) return allowed;
      return allowed.filter(panel => enabledTypes.includes(panel.type));
    }

    _initPanelTypeGrid() {
      const grid = this.tileSelector.querySelector(`#panel-type-grid-${this.selectionId}`);
      if (!grid) {
        console.error(`Panel type grid with ID panel-type-grid-${this.selectionId} not found`);
        return;
      }
      this._fillPanelTypeGrid(grid);
      // the administrator can change which panels exist while the page is open
      const stop = Policy.onChange(() => {
        if (!this.tileSelector.isConnected) { stop(); return; }
        this._fillPanelTypeGrid(grid);
        if (typeof this._applyMemoryState === 'function') this._applyMemoryState();
      });
    }

    _fillPanelTypeGrid(grid) {
      grid.innerHTML = '';
      this.panelTypes.forEach(panel => {
        const option = document.createElement('div');
        option.className = 'selection-panel-option panel-type-option';
        option.dataset.type = panel.type;
        option.innerHTML = `
          <div class="tile-type-icon">
            <i class="${panel.icon} fa-3x"></i>
          </div>
          <div class="tile-type-label">${panel.label}</div>
        `;
        option.addEventListener('click', () => {
          this.createPanelFromType(panel.type);
          if (this.variant === "welcome") {
            this.hideHeader();
            this.toggleSessions(false);
          }
        });
        grid.appendChild(option);
      });
    }
  
    /**
     * Helper to format a panel type into a human-friendly title.
     * Uses the label from centralized panel type definitions
     */
    _formatPanelType(panelType) {
      // Use the label from centralized panel type definitions
      const panelTypeObj = Config.PANEL_TYPES.find(pt => pt.type === panelType);
      if (panelTypeObj && panelTypeObj.label) {
        return panelTypeObj.label;
      }
      
      // Fallback to original formatting
      return panelType.replace(/-/g, ' ').replace(/\b\w/g, char => char.toUpperCase());
    }
  
    /**
     * The title of a new panel of a type: the type's own word for one where it has one ("Grouping 1"), else its
     * label ("Cell Plot 1"), made unique.
     */
    _newTitle(panelType) {
      const info = Config.panelTypeInfo(panelType);
      return this.generateUniqueName(`${(info && info.title) || this._formatPanelType(panelType)} 1`);
    }

    /**
     * Create a panel based on the type.
     * For "welcome", use the layoutManager; for "pane", call createPanel directly and remove the tile.
     */
    createPanelFromType(panelType) {
      if (this.variant === "welcome") {
        const parentContainer = this.tileSelector.parentElement;
        if (!parentContainer) {
          this.layoutManager.createPanelWithSelectionTile(
            this.container,
            this.tileSelector,
            this.createPanel,
            panelType,
            onDefault(panelType, {})
          );
        } else {
          this.layoutManager.createPanelWithSelectionTile(
            parentContainer,
            this.tileSelector,
            this.createPanel,
            panelType,
            onDefault(panelType, {})
          );
        }
        // After creating the first panel, always hide the header and sessions,
        // and show the clone section if there are panels
        if (this.panels.size > 0) {
          this.hideHeader();
          this.toggleSessions(false);
          const cloneSection = this.tileSelector.querySelector(`#clone-panel-section-${this.selectionId}`);
          if (cloneSection) cloneSection.style.display = 'block';
        }
      } else if (this.variant === "pane") {
        const newId = `${panelType}-${Date.now()}`;
        // a new plot is on Default: it follows the session's default look (utils/session-style.js)
        const config = onDefault(panelType, {
          id: newId,
          title: this._newTitle(panelType)
        });
        const parentPane = this.tileSelector.closest('.split-pane') || this.container;
        this.createPanel(panelType, config, parentPane);
        this.remove();
      }
    }
  
    // --- Source Panel Grid Section ---
    _initSourcePanelGrid() {
      // For both variants: in "welcome" the clone section is hidden initially,
      // in "pane" it is always visible.
      const grid = this.tileSelector.querySelector(`#source-panel-grid-${this.selectionId}`);
      if (!grid) {
        console.error(`Source panel grid with ID source-panel-grid-${this.selectionId} not found`);
        return;
      }
      this._populateSourcePanelGrid(grid);
    }
  
    _createSourcePanelOption(panel, id, grid) {
      const option = document.createElement('div');
      option.className = 'selection-panel-option source-panel-option';
      option.dataset.id = id;
      if (!this.activePanels.has(panel)) {
        option.classList.add('closed-panel');
      }
      
      // Get the icon from centralized panel definitions
      const panelType = panel.getType();
      const panelId = panel.getId();
      const panelTitle = panel.getTitle();
      const panelConfig = Config.PANEL_TYPES.find(pt => pt.type === panelType);
      const typeIcon = panelConfig ? panelConfig.icon : 'fas fa-cube';
      
      // Titles and ids come from links and panel sets: built as DOM, never as markup.
      const icon = document.createElement('div');
      icon.className = 'tile-type-icon';
      const iconEl = document.createElement('i');
      iconEl.className = `${typeIcon} fa-3x`;
      icon.appendChild(iconEl);
      const label = document.createElement('div');
      label.className = 'tile-type-label';
      label.textContent = panelTitle;
      const originTag = document.createElement('div');
      originTag.className = 'panel-origin-tag';
      originTag.hidden = true;
      option.append(icon, label, originTag);
      if (!this.activePanels.has(panel)) {
        const closed = document.createElement('div');
        closed.className = 'panel-status panel-closed-btn';
        closed.dataset.id = id;
        closed.dataset.type = panelType;
        closed.textContent = 'Closed';
        const del = document.createElement('button');
        del.className = 'delete-panel-btn';
        del.dataset.id = id;
        del.title = 'Delete';
        del.textContent = '\u00d7';
        option.append(closed, del);
      }
      
      // A panel added from a panel set ("Add to closed panels") says which,
      // and that it was saved on another dataset when it was
      const origin = panel._addedFrom;
      const tag = option.querySelector('.panel-origin-tag');
      if (origin && tag) {
        tag.hidden = false;
        // "other dataset" first: a long set name is cut at the end
        tag.textContent = (origin.otherDataset ? 'other dataset · ' : '') + `from ${origin.set}`;
        tag.title = origin.otherDataset
          ? `Added from the panel set "${origin.set}", saved on ${origin.otherDataset}`
          : `Added from the panel set "${origin.set}"`;
        if (origin.otherDataset) tag.classList.add('other-dataset');
      }

      // Add hover effect to change "Closed" to "Reopen" for closed panels
      const statusBtn = option.querySelector('.panel-closed-btn');
      if (statusBtn) {
        statusBtn.addEventListener('mouseenter', function() {
          this.innerText = 'Reopen';
          this.classList.add('panel-reopen-btn');
        });
        
        statusBtn.addEventListener('mouseleave', function() {
          this.innerText = 'Closed';
          this.classList.remove('panel-reopen-btn');
        });
        
        statusBtn.addEventListener('click', (e) => {
          e.stopPropagation(); // Stop propagation to prevent the container click
          const panelId = e.target.dataset.id;
          const panelType = e.target.dataset.type;
          this._reopenPanel(panelId, panelType, grid);
        });
      }
      option.addEventListener('click', (e) => {
        if (e.target.classList.contains('delete-panel-btn') ||
            e.target.closest('.delete-panel-btn') || 
            e.target.classList.contains('panel-closed-btn') ||
            e.target.closest('.panel-closed-btn')) {
          return;
        }
        
        // For regular clicks on the panel, clone/duplicate the panel instead of reopening
        const config = JSON.parse(JSON.stringify(panel.getConfig()));
        config.id = `${panelType}-${Date.now()}`;
        
        // Always ensure unique titles for duplicated panels
        config.title = this.generateUniqueName(panelTitle);
        config._closed = false;
        
        // For cloning, we don't delete the original panel
        this._populateSourcePanelGrid(grid);
        if (this.variant === "welcome") {
          const parentContainer = this.tileSelector.parentElement;
          if (!parentContainer) {
            this.layoutManager.createPanelWithSelectionTile(
              this.container,
              this.tileSelector,
              this.createPanel,
              panelType,
              config
            );
          } else {
            this.layoutManager.createPanelWithSelectionTile(
              parentContainer,
              this.tileSelector,
              this.createPanel,
              panelType,
              config
            );
          }
        } else if (this.variant === "pane") {
          const parentPane = this.tileSelector.closest('.split-pane') || this.container;
          this.createPanel(panelType, config, parentPane);
          this.remove();
        }
      });
      return option;
    }
  
    /**
     * The × of a closed panel. A panel in use (another panel's configuration names it: panel-references.js) is deleted
     * on a second press: the first turns the button into the question, "Delete 'T cell score'? 2 plots and 1 table use
     * it." (design-gene-signature 7.1, GRP-13), as Clear closed panels does. Escape, a focus move or a few seconds
     * put it back. A panel nothing uses is deleted at once, as before.
     * @private
     */
    _armDelete(button, panelId) {
      const users = usersOf(panelId);
      if (!users.length || button.dataset.armed === '1') return false;
      const panel = this.panels.get(panelId);
      const question = deleteInUseText(panel ? panel.getTitle() : panelId, users);
      const was = { text: button.textContent, title: button.title };
      button.dataset.armed = '1';
      button.textContent = 'Delete?';
      button.setAttribute('aria-label', question);
      button.title = question;
      button.classList.add('tile-delete-armed');
      const line = document.createElement('div');
      line.className = 'delete-panel-question';
      line.setAttribute('role', 'status');
      line.textContent = question;
      line.addEventListener('click', (e) => e.stopPropagation());
      const option = button.closest('.source-panel-option');
      if (option) { option.appendChild(line); option.classList.add('is-delete-armed'); }
      const disarm = () => {
        clearTimeout(timer);
        button.removeEventListener('blur', disarm);
        button.removeEventListener('keydown', onKey);
        line.remove();
        if (option) option.classList.remove('is-delete-armed');
        if (button.dataset.armed !== '1') return;
        delete button.dataset.armed;
        button.textContent = was.text;
        button.title = was.title;
        button.removeAttribute('aria-label');
        button.classList.remove('tile-delete-armed');
      };
      const onKey = (e) => { if (e.key === 'Escape') { e.preventDefault(); e.stopPropagation(); disarm(); } };
      const timer = setTimeout(disarm, 6000);
      button.addEventListener('blur', disarm);
      button.addEventListener('keydown', onKey);
      return true;
    }

    _attachDeleteHandlers(grid) {
      grid.querySelectorAll('.delete-panel-btn').forEach(button => {
        button.addEventListener('click', (e) => {
          e.stopPropagation();
          const panelId = button.dataset.id;
          if (panelId && this._armDelete(button, panelId)) return;
          if (panelId) {
            const panelInstance = this.panels.get(panelId);
            if (panelInstance) {
              const type = panelInstance.getType();
              if (this.panelsByType.has(type)) {
                this.panelsByType.get(type).delete(panelInstance);
              }
              this.panels.delete(panelId);
            }
            
            // Update the current grid
            this._populateSourcePanelGrid(grid);
            
            // Update all selection tiles by finding PanelManager's updateSourcePanelSelection function
            if (window.PanelManager && typeof window.PanelManager.updateSourcePanelSelection === 'function') {
              window.PanelManager.updateSourcePanelSelection();
            }
          }
        });
      });
    }
  
    /**
     * Populates the source panel grid with available panels
     * @param {HTMLElement} grid - The grid element to populate
     * @returns {boolean} - Whether any panels were found to populate the grid
     * @private
     */
    _populateSourcePanelGrid(grid) {
      if (!grid) {
        console.error('Source panel grid element not found');
        return false;
      }
      grid.innerHTML = '';
      
      // Populate the panel grid
      const allPanels = new Map(this.panels);
      let hasPanels = false;
      let hasClosedPanels = false;
      
      allPanels.forEach((panel, id) => {
        // a panel the administrator disabled stands as a placeholder and is not duplicated
        if (!Policy.panelEnabled(panelTypeFromTileId(id))) return;
        hasPanels = true;
        if (!this.activePanels.has(panel)) {
          hasClosedPanels = true;
        }
        const option = this._createSourcePanelOption(panel, id, grid);
        grid.appendChild(option);
      });
      
      this._attachDeleteHandlers(grid);
      if (this.tileSelector) this._applyMemoryState();
      
      // Update the clear button visibility
      this._updateClearButtonVisibility(hasClosedPanels);
      
      if (!hasPanels) {
        grid.innerHTML = '<div class="no-sessions">No panels available to clone</div>';
      }
      return hasPanels;
    }

    /**
     * Update the visibility of the clear button based on whether there are closed panels
     * @param {boolean} hasClosedPanels - Whether there are closed panels
     * @private 
     */
    _updateClearButtonVisibility(hasClosedPanels) {
      // Find the clear button in both variants
      const welcomeClearButton = document.getElementById(`clear-closed-panels-${this.selectionId}`);
      const paneClearButton = document.getElementById(`clear-closed-panels-pane-${this.selectionId}`);
      
      // Add click handlers if the buttons exist and don't already have them
      if (welcomeClearButton && !welcomeClearButton._hasClickHandler) {
        welcomeClearButton.addEventListener('click', (e) => {
          e.stopPropagation();
          e.preventDefault();
          this._clearClosedPanels(e.currentTarget);
        });
        welcomeClearButton._hasClickHandler = true;
      }
      
      if (paneClearButton && !paneClearButton._hasClickHandler) {
        paneClearButton.addEventListener('click', (e) => {
          e.stopPropagation();
          e.preventDefault();
          this._clearClosedPanels(e.currentTarget);
        });
        paneClearButton._hasClickHandler = true;
      }
      
      // Set button visibility based on which one exists and whether there are closed panels
      if (welcomeClearButton) {
        welcomeClearButton.style.display = hasClosedPanels ? 'block' : 'none';
      }
      
      if (paneClearButton) {
        paneClearButton.style.display = hasClosedPanels ? 'block' : 'none';
      }

      // with every closed panel in use there is nothing to clear
      const closed = this._closedPanelIds();
      const allInUse = closed.length > 0 && keptInUse(closed).size === closed.length;
      for (const button of [welcomeClearButton, paneClearButton]) {
        if (!button) continue;
        button.disabled = allInUse;
        if (allInUse) button.title = 'All closed panels are in use.';
        else button.removeAttribute('title');
      }
    }
    
    /** The ids of the closed panels. @private */
    _closedPanelIds() {
      const ids = [];
      this.panels.forEach((panel, id) => {
        if (!this.activePanels.has(panel)) ids.push(id);
      });
      return ids;
    }

    /**
     * Clear the closed panels after confirmation: the first press turns the
     * button into the question, the second (within a few seconds) deletes.
     * In place, with no dialog. A closed panel in use (an open panel, or a
     * kept one, refers to it: utils/panel-references.js) stays, and a notice
     * says how many did.
     * @param {HTMLElement} [button] - the Clear button that was pressed
     * @private
     */
    _clearClosedPanels(button = null) {
      const closedPanels = [];
      
      // Collect all closed panels
      this.panels.forEach((panel, id) => {
        if (!this.activePanels.has(panel)) {
          closedPanels.push({ panel, id });
        }
      });
      
      if (closedPanels.length === 0) {
        return;
      }
      // asked again on the second press: a use may have come or gone in between
      const kept = keptInUse(closedPanels.map(({ id }) => id));
      const doomed = closedPanels.length - kept.size;
      if (!doomed) return;
      
      if (button && button.dataset.armed !== '1') {
        const label = button.innerHTML;
        button.dataset.armed = '1';
        button.textContent = kept.size
          ? `Delete ${doomed} closed panel${doomed === 1 ? '' : 's'}? ${kept.size} in use stay${kept.size === 1 ? 's' : ''}.`
          : `Delete all ${closedPanels.length} closed panels?`;
        const disarm = () => {
          clearTimeout(timer);
          button.removeEventListener('blur', disarm);
          if (button.dataset.armed !== '1') return;
          delete button.dataset.armed;
          button.innerHTML = label;
        };
        const timer = setTimeout(disarm, 6000);
        button.addEventListener('blur', disarm);
        return;
      }
      if (button) {
        delete button.dataset.armed;
        button.innerHTML = '<i class="fas fa-trash-alt"></i> Clear closed panels';
      }

        // Delete the closed panels nothing that stays uses
        closedPanels.forEach(({ panel, id }) => {
          if (kept.has(id)) return;
          const type = panel.getType();
          if (this.panelsByType.has(type)) {
            this.panelsByType.get(type).delete(panel);
          }
          this.panels.delete(id);
        });
        
        // Find the grid and refresh it
        const grid = this.tileSelector.querySelector(`.source-selection-grid`);
        if (grid) {
          this._populateSourcePanelGrid(grid);
        }
        
        // Update all selection tiles globally
        if (window.PanelManager && typeof window.PanelManager.updateSourcePanelSelection === 'function') {
          window.PanelManager.updateSourcePanelSelection();
        }
        if (kept.size) {
          notify('Closed panels cleared', kept.size === 1 ? 'Kept 1 closed panel in use.' : `Kept ${kept.size} closed panels in use.`, 'info');
        }
    }
  
    // --- Sessions Section (Only for "welcome") ---
    _initSessionsList() {
      const list = this.tileSelector.querySelector(`#sessions-list-${this.selectionId}`);
      if (!list) {
        console.error(`Sessions list with ID sessions-list-${this.selectionId} not found`);
        return;
      }
      
      // Use either provided sessionManager or global window.sessionManager
      const sessionManager = this.sessionManager || window.sessionManager;
      
      if (!sessionManager) {
        console.error('SessionManager not available');
        list.innerHTML = '<div class="no-sessions">Session manager not available</div>';
        return;
      }
      
      // Check if preview functions are loaded
      const previewsAvailable = window._loadAllSessionPreviews && window._updatePanelPreview;
      
      // Show loading state
      list.innerHTML = '<div class="no-sessions">Loading sessions...</div>';
      
      // Get sessions list
      sessionManager.listSessions().then(sessions => {
        if (sessions && sessions.length > 0) {
          list.innerHTML = '';
          
          // Create items
          sessions.forEach(session => {
            list.appendChild(this._createSessionItem(session));
          });
          
          // Load previews if available
          if (previewsAvailable) {
            this._loadSessionPreviews(sessions);
          } else {
            // If previews aren't available, show placeholder text
            document.querySelectorAll('.session-card-preview').forEach(container => {
              container.innerHTML = '<div class="panel-preview-empty">Panel info will appear here</div>';
            });
            
            // Try again after a short delay in case the functions are being loaded
            setTimeout(() => {
              if (window._loadAllSessionPreviews) {
                this._loadSessionPreviews(sessions);
              }
            }, 1000);
          }
        } else {
          list.innerHTML = '<div class="no-sessions">No saved panel sets available</div>';
        }
      }).catch(error => {
        console.error('Error loading panel sets:', error);
        list.innerHTML = '<div class="no-sessions">Error loading panel sets</div>';
      });
    }
    
    /**
     * Load panel previews for session items
     * @param {Array} sessions - List of session objects
     * @private
     */
    _loadSessionPreviews(sessions) {
      // Use the global function from main.js to load all previews
      if (window._loadAllSessionPreviews) {
        window._loadAllSessionPreviews(sessions);
      } else {
        console.warn('Global preview loading function not available');
        
        // If the function isn't available, show a message in the preview containers
        sessions.forEach(session => {
          const previewContainers = document.querySelectorAll(
            `.session-card-preview[data-session-name="${CSS.escape(String(session.name))}"]`
          );
          
          previewContainers.forEach(container => {
            container.innerHTML = `<div class="panel-preview-empty">Preview unavailable</div>`;
          });
        });
      }
    }
  
    _createSessionItem(session) {
      if (session.isLastSession) {
        // a last session (utils/last-session-card.js): drawn only when Restore is pressed
        const sm = this.sessionManager || window.sessionManager;
        return lastSessionElement(session, session.lastIndex || 0, {
          className: 'session-item',
          restore: (opts) => sm.restoreLastSession(session.entry.key, opts),
          forget: () => sm.deleteLastSession(session.entry.key),
          status: sm.getPanelSetStatus(session.entry.session),
          getCurrent: () => (sm.getCurrentDatasetInfo ? sm.getCurrentDatasetInfo() : {}),
          pageReady: () => (sm.isReady && !sm.isReady() ? sm.whenReady() : null),
          download: () => sm.downloadLastSession(session.entry.key, session.lastIndex || 0),
          done: () => { if (this.variant != "welcome") this.remove(); }
        });
      }
      const item = document.createElement('div');
      item.className = 'session-item';
      
      // Add special class for autosave session
      if (session.isAutosave) {
        item.classList.add('autosave');
        item.style.borderColor = 'var(--az-cyan)';
        item.style.backgroundColor = 'var(--az-surface-2)';
      }
      
      // Create the panel preview placeholder
      // names and dataset labels come from panel-set files other people made: escaped
      const safeName = escapeHtml(session.name);
      const safeDataset = escapeHtml(session.datasetName || session.dataset);
      const panelPreview = `<div class="session-card-preview" data-session-name="${safeName}">
        <div class="panel-preview-loading">
          <i class="fas fa-spinner fa-pulse"></i>
        </div>
      </div>`;
      
      item.innerHTML = `
        <div class="session-info">
          <div class="session-name" title="${safeName}">
            <span class="truncate-text">${safeName}</span>
            ${session.isAutosave ? 
              `<span class="autosave-indicator" style="margin-left: 8px;">Auto</span>` 
              : ''}
          </div>
          <div class="session-date">${escapeHtml(panelSetDayText(session.timestamp))}</div>
          <div class="session-dataset-row"><div class="session-dataset truncate-text" title="${safeDataset}">${safeDataset}</div></div>
        </div>
        ${panelPreview}
      `;

      // Use either provided sessionManager or global window.sessionManager
      const sessionManager = this.sessionManager || window.sessionManager;

      if (!session.isAutosave) {
        // The same Load buttons as the Load dialog, compact: one highlighted
        // Load and small icons for its ablations (panelset-load-ui.js)
        const badge = createDatasetBadge();
        const styleBadge = createStyleBadge();
        item.querySelector('.session-dataset-row').append(badge.el, styleBadge.el);
        const actions = createLoadActions({
          compact: true,
          getCurrent: () => (sessionManager && sessionManager.getCurrentDatasetInfo
            ? sessionManager.getCurrentDatasetInfo() : {}),
          pageReady: () => (sessionManager && sessionManager.isReady && !sessionManager.isReady()
            ? sessionManager.whenReady() : null),
          onLoad: async (mode) => {
            if (!sessionManager) { console.error('SessionManager not available, cannot load session'); return; }
            actions.setBusy(true);
            try {
              if (this.variant != "welcome") this.remove();
              const result = await sessionManager.loadSession(session.name, { mode });
              if (result && result.status === 'error') notify('Panel set not loaded', result.message, 'error');
            } finally {
              if (item.isConnected) actions.setBusy(false);
            }
          },
          download: async () => {
            const result = sessionManager && sessionManager.exportSession ? await sessionManager.exportSession(session.name) : null;
            if (result && result.status !== 'success') notify('Panel set not downloaded', result.message, 'error');
          }
        });
        item.appendChild(actions.el);
        if (sessionManager && sessionManager.getPanelSetStatus) {
          actions.setReady(sessionManager.getPanelSetStatus(session.name).then(st => {
            if (!item.isConnected) return;
            actions.update(st);
            badge.update(st);
            styleBadge.update(st);
          }));
        }
      } else {
        // the autosave restores whole, as before
        item.style.cursor = 'pointer';
        item.addEventListener('click', async () => {
          if (this.variant != "welcome") this.remove();
          if (sessionManager) await sessionManager.loadSession(session.name);
        });
      }

      return item;
    }
  
    // --- Close Button Behavior ---
    _attachCloseButton() {
      const closeBtn = this.tileSelector.querySelector(`#close-selection-${this.selectionId}`);
      if (closeBtn) {
        if (this.variant === "welcome") {
          // For welcome tiles, hide the button.
          closeBtn.style.display = 'none';
        } else if (this.variant === "pane") {
          // For pane tiles, attach a click event to remove the tile and close the pane.
          closeBtn.addEventListener('click', () => {
            if (this.layoutManager && typeof this.layoutManager.closePanel === 'function') {
                this.layoutManager.closePanel(this.tileSelector);
                delete this.tileSelector._selectionTileInstance;
            } else {
                this.remove();
            }
          });
        }
      } else {
        console.error(`Close button with ID close-selection-${this.selectionId} not found`);
      }
    }
  
    // --- Public Methods ---
    /**
     * In welcome variant, update the source panel grid (and show the clone section).
     * If no panels are available in welcome variant, show the sessions panel instead.
     * @returns {boolean} - Whether any panels were found to populate the grid
     */
    updateSourcePanelGrid() {
      const grid = this.tileSelector.querySelector(`#source-panel-grid-${this.selectionId}`);
      
      if (this.variant === "welcome") {
        const cloneSection = this.tileSelector.querySelector(`#clone-panel-section-${this.selectionId}`);
        if (cloneSection) cloneSection.style.display = 'block';
        
        const hasPanels = this._populateSourcePanelGrid(grid);
        
        // If no panels available and this is welcome tile
        if (!hasPanels) {
          // Clear any autosave since there are no panels to restore
          const sessionManager = this.sessionManager || window.sessionManager;
          if (sessionManager && typeof sessionManager.clearAutosave === 'function') {
            console.log('No panels available, clearing autosave');
            sessionManager.clearAutosave();
          }
          
          // If sessions section is enabled, show it
          if (this.showSessions) {
            // Hide the clone section
            if (cloneSection) cloneSection.style.display = 'none';
            
            // Show the sessions section
            const sessionsSection = this.tileSelector.querySelector(`#selection-section-${this.selectionId}`);
            if (sessionsSection) {
              sessionsSection.style.display = 'block';
              // Refresh the sessions list to make sure it's up to date
              this.refreshSessionsList();
            }
          }
        }
        
        return hasPanels;
      } else {
        return this._populateSourcePanelGrid(grid);
      }
    }
  
    /**
     * Toggle the visibility of the sessions section (only applicable for welcome variant).
     *
     * @param {boolean} show - True to show, false to hide.
     */
    toggleSessions(show) {
      const sessionsSection = this.tileSelector.querySelector(`#selection-section-${this.selectionId}`);
      if (sessionsSection) {
        sessionsSection.style.display = show ? '' : 'none';
      }
    }
  
    /**
     * Hide the header.
     */
    hideHeader() {
      const header = this.tileSelector.querySelector('.tile-selection-header');
      if (header) header.style.display = 'none';
    }

    /**
     * Restore the welcome header to its default content and make it visible.
     *
     * Used as a fallback when a restore or deep-link opened no panels: the header
     * may have been replaced with a "restoring previous panel set..." spinner, so
     * we put the standard "Welcome to AnnZarro / Get started by choosing a panel
     * type" prompt back. The "Create New Panel" grid is always present in the
     * welcome variant, so the user can immediately open a panel.
     */
    showWelcomeHeader() {
      const header = this.tileSelector.querySelector('.tile-selection-header');
      if (!header) return;
      header.style.display = '';
      if (this.variant === "welcome") {
        // Mirror the default welcome header (the close button is hidden for
        // welcome tiles, so we omit it rather than ship a dead control).
        header.innerHTML = `
              <h2>Welcome to AnnZarro</h2>
              <p>Get started by choosing a panel type</p>
        `;
      }
    }
  
    /**
     * Refresh the sessions list manually (only applicable for welcome variant).
     */
    refreshSessionsList() {
      if (this.variant === "welcome" && this.showSessions) {
        this._initSessionsList();
      }
    }
  
    /**
     * Remove the selection tile from the DOM.
     */
    remove() {
      delete this.tileSelector._selectionTileInstance;
      this.tileSelector.remove();
    }

    /**
     * Reopen a closed panel with the same ID (instead of cloning)
     * @param {string} panelId - ID of the panel to reopen
     * @param {string} panelType - Type of the panel to reopen
     * @param {HTMLElement} grid - The source panel grid element to update
     * @private
     */
    _reopenPanel(panelId, panelType, grid) {
      const panel = this.panels.get(panelId);
      if (!panel) return;
      
      // Check if the panel is active (should not be)
      if (this.activePanels.has(panel)) {
        console.warn('Cannot reopen an already active panel:', panelId);
        return;
      }
      
      // Get the panel configuration
      const config = JSON.parse(JSON.stringify(panel.getConfig()));
      config._closed = false; // Mark as not closed
      
      // Keep the SAME ID to maintain references from other panels
      config.id = panelId;
      
      // Create a backup of the panel to restore in case of failure
      const backupPanel = panel;
      
      try {
        // Remove the panel from panels map and type-specific collection
        if (this.panelsByType.has(panelType)) {
          this.panelsByType.get(panelType).delete(panel);
        }
        this.panels.delete(panelId);
        
        // Create the new panel using the same ID
        let newPanel;
        
        if (this.variant === "welcome") {
          const parentContainer = this.tileSelector.parentElement;
          if (!parentContainer) {
            newPanel = this.layoutManager.createPanelWithSelectionTile(
              this.container,
              this.tileSelector,
              this.createPanel,
              panelType,
              config
            );
          } else {
            newPanel = this.layoutManager.createPanelWithSelectionTile(
              parentContainer,
              this.tileSelector,
              this.createPanel,
              panelType,
              config
            );
          }
        } else if (this.variant === "pane") {
          const parentPane = this.tileSelector.closest('.split-pane') || this.container;
          newPanel = this.createPanel(panelType, config, parentPane);
          this.remove();
        }
        
        // If panel creation failed, restore the backup
        if (!newPanel) {
          console.error('Failed to reopen panel:', panelId);
          if (this.panelsByType.has(panelType)) {
            this.panelsByType.get(panelType).add(backupPanel);
          }
          this.panels.set(panelId, backupPanel);
          this._populateSourcePanelGrid(grid);
        }
      } catch (error) {
        console.error('Error reopening panel:', error);
        // Restore the original panel on error
        if (this.panelsByType.has(panelType)) {
          this.panelsByType.get(panelType).add(backupPanel);
        }
        this.panels.set(panelId, backupPanel);
        this._populateSourcePanelGrid(grid);
      }
    }
  }

// The saved layout of the panel set last loaded with its panels closed:
// {count, open()} or null. Every chooser shows it above its panel list.
