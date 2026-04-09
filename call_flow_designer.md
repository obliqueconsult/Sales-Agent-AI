# Call Flow Designer Tab — Complete Frontend Structure

---

## 1. FILE LOCATIONS & ENTRY POINT

**Main Component File:**
- `frontend/components/call-flow-designer-tab.tsx` — 3596 lines, single-file implementation of the entire tab

**Registration:**
- `frontend/app/page.tsx`
  - Line 14: import of `CallFlowDesignerTab`
  - Line 318: render inside tab switcher
  - Tab ID: `"flow"`
  - Icon: `Workflow` (lucide-react)
  - Label: `"Call Flow Designer"`
  - Position: 6th tab in main navigation

---

## 2. DEPENDENCIES & IMPORTS

### React Flow Library (`@xyflow/react`)
```
ReactFlow, ReactFlowProvider, addEdge, Background, Controls
BaseEdge, MiniMap, useEdgesState, useNodesState, useReactFlow
getSmoothStepPath, Handle, MarkerType, Position
Connection, Edge, EdgeProps, Node, NodeProps
OnEdgesChange, OnNodesChange, ReactFlowInstance
```

### UI Components (`/components/ui/`)
```
Card, Button, Input, Label, Textarea, Badge, Separator
Dialog, DialogContent, DialogHeader, DialogTitle
```

### Icons (`lucide-react`)
```
GitBranch, Plus, Undo2, Redo2, ZoomIn, ZoomOut, Sparkles, Workflow, Cpu, Wand2
ShieldCheck, Database, FileJson, CheckCircle2, AlertTriangle, ArrowRight
FolderOpen, Settings2, Trash2, ArrowUpRight
```

### API & Utilities
```
@/lib/api    → api.ts (backend HTTP calls)
@/lib/utils  → cn() utility (className merging)
```

---

## 3. TYPE DEFINITIONS & INTERFACES

### Node Types (6 total)
```typescript
type FlowNodeType = "brain" | "start" | "action" | "message" | "decision" | "end"
```

### FlowNodeData
```typescript
interface FlowNodeData {
  nodeType: FlowNodeType
  title: string
  description: string
  outputs: number  // number of outgoing connection handles
}
```

### FlowNode / FlowEdge
```typescript
type FlowNode = Node<FlowNodeData>   // @xyflow/react Node
type FlowEdge = Edge                  // @xyflow/react Edge
```

### NodeDraft (per-node configuration)
```typescript
interface NodeDraft {
  name: string
  description: string
  system_prompt: string          // Brain only (readonly until compiled)
  debouncer_key: string
  model_id: string
  temperature: string
  max_tokens: string
  greeting_message: string       // Start only
  locale: string                 // Start only
  api_endpoint: string           // Action only
  http_method: string            // Action only (GET/POST/PUT/PATCH)
  api_parameters: string         // Action only (JSON string)
  request_headers: string        // Action only (JSON string)
  auth_connection_id: string     // Action only
  retry_count: string            // Action only
  retry_strategy: string         // Action only (fixed/exponential/linear)
  success_condition: string      // Action only
  failure_condition: string      // Action only
  decision_source: string        // Decision only (JSONPath)
  final_message: string          // End only
  post_action: string            // End only
}
```

### ActionParameterRow
```typescript
interface ActionParameterRow {
  id: string
  key: string
  value: string
  optional: boolean
}
```

### ActionHeaderRow
```typescript
interface ActionHeaderRow {
  id: string
  key: string
  value: string
}
```

### FlowListItem
```typescript
interface FlowListItem {
  flow_id: string
  name: string
  description?: string | null
  status: string           // "draft" | "published"
  created_at: string
  updated_at: string
  published_at?: string | null
}
```

### FlowRecord (full flow from API)
```typescript
interface FlowRecord extends FlowListItem {
  graph: {
    nodes?: FlowNode[]
    edges?: FlowEdge[]
  }
  node_configs?: Record<string, NodeDraft>
  agent_id?: string | null
}
```

### FlowSnapshot (undo/redo history entry)
```typescript
type FlowSnapshot = {
  nodes: FlowNode[]
  edges: FlowEdge[]
}
```

### FlowTemplate
```typescript
type FlowTemplate = {
  nodes: FlowNode[]
  edges: FlowEdge[]
  nodeDrafts: Record<string, NodeDraft>
  actionParameterRowsByNode: Record<string, ActionParameterRow[]>
  actionHeaderRowsByNode: Record<string, ActionHeaderRow[]>
}
```

### NodeHandleDefinition
```typescript
type NodeHandleDefinition = {
  id: string
  type: "source" | "target"
  position: Position
  style?: CSSProperties
  label?: string
  labelClassName?: string
  labelStyle?: CSSProperties
  isConnectableStart?: boolean
  isConnectableEnd?: boolean
}
```

---

## 4. CONSTANTS & CONFIGURATION

### Zoom Settings
```typescript
const MIN_ZOOM = 0.4
const MAX_ZOOM = 1.6
const INITIAL_ZOOM = 1.1
```

### Node Styling by Type

**Background gradients (`nodeTypeStyles`):**
```typescript
brain:    "border-2 border-black bg-gradient-to-br from-violet-950 via-violet-900 to-fuchsia-900"
start:    "border-2 border-black bg-gradient-to-br from-emerald-950 via-emerald-900 to-teal-900"
action:   "border-2 border-black bg-gradient-to-br from-sky-950 via-sky-900 to-cyan-900"
message:  "border-2 border-black bg-gradient-to-br from-indigo-950 via-indigo-900 to-blue-900"
decision: "border-2 border-black bg-gradient-to-br from-amber-950 via-orange-900 to-amber-800"
end:      "border-2 border-black bg-gradient-to-br from-rose-950 via-rose-900 to-red-900"
```

**Clip/shape styles (`nodeShapeStyles`):**
```typescript
brain:    "rounded-[24px]"
start:    "rounded-[999px]"   // circle
action:   "rounded-2xl"
message:  "[clip-path:polygon(10%_0%,100%_0%,90%_100%,0%_100%)]"   // parallelogram
decision: "[clip-path:polygon(50%_3%,97%_50%,50%_97%,3%_50%)]"     // diamond
end:      "rounded-[999px]"   // circle
```

**Frame min-heights (`nodeFrameStyles`):**
```typescript
brain, start, action, message, end: "min-h-[36px]"
decision:                           "min-h-[56px]"
```

**Type badge colors (`nodeTypeBadges`):**
```typescript
brain:    "bg-violet-100 text-violet-700 border-violet-200"
start:    "bg-emerald-100 text-emerald-700 border-emerald-200"
action:   "bg-sky-100 text-sky-700 border-sky-200"
message:  "bg-indigo-100 text-indigo-700 border-indigo-200"
decision: "bg-amber-100 text-amber-700 border-amber-200"
end:      "bg-rose-100 text-rose-700 border-rose-200"
```

**Output handle labels (`outputLabelsByType`):**
```typescript
brain:    ["bind"]
start:    ["next"]
action:   ["success", "failure"]
message:  ["next", "reprompt"]
decision: ["YES", "NO"]
end:      []
```

### Palette Nodes (toolbar entries)
```typescript
const paletteNodes = [
  { type: "brain",    title: "Brain",    color: "from-violet-500 to-fuchsia-500", icon: "🧠", locked: true  },
  { type: "start",    title: "Start",    color: "from-emerald-500 to-teal-500",   icon: "▶️", locked: true  },
  { type: "action",   title: "Action",   color: "from-sky-500 to-cyan-500",       icon: "⚡", locked: false },
  { type: "message",  title: "Message",  color: "from-indigo-500 to-blue-500",    icon: "💬", locked: false },
  { type: "decision", title: "Decision", color: "from-amber-500 to-orange-500",   icon: "❓", locked: false },
  { type: "end",      title: "End",      color: "from-rose-500 to-red-500",       icon: "⏹️", locked: false },
]
```
> `locked: true` means Brain and Start cannot be dragged/added again (singleton nodes).

### Node Handles (Connection Points) per Node Type

**Brain node:**
- Source (right): `"brain-source-right"` — label `"bind"`

**Start node:**
- Target (left): `"start-target-left"`
- Source (right): `"start-source-right"` — label `"next"`

**Action node:**
- Target (left): `"action-target-left"`
- Source (right-top): `"action-source-success"` — label `"success"`
- Source (right-bottom): `"action-source-failure"` — label `"failure"`

**Message node:**
- Target (left): `"message-target-left"`
- Source (right-top): `"message-source-next"` — label `"next"`
- Source (right-bottom): `"message-source-reprompt"` — label `"reprompt"`

**Decision node:**
- Target (left): `"decision-target-left"`
- Source (right-top): `"decision-source-yes"` — label `"YES"`
- Source (right-bottom): `"decision-source-no"` — label `"NO"`

**End node:**
- Target (left): `"end-target-left"` — up to 2 edges may connect; no source handles

### Default Edge Style
```typescript
const defaultEdgeStyle = {
  type: "flowEdge",
  markerEnd: { type: MarkerType.ArrowClosed, width: 16, height: 16, color: "#0f172a" },
  style: { stroke: "#0f172a", strokeWidth: 1.8 },
  labelStyle: { fill: "#0f172a", fontSize: 10 },
  zIndex: 1000,
}
```

### Demo Template
- **Name:** Debit Card Activation flow
- **Nodes:** 17 pre-configured nodes
- **Base URL:** `https://bipyramidal-sanora-trimly.ngrok-free.dev`
- **Purpose:** One-click example of a complete real-world flow

---

## 5. STATE MANAGEMENT

All state lives inside the `CallFlowDesignerTab` component (no external store).

### Graph State
```typescript
const [nodes, setNodes] = useNodesState(initialFlowNodes)
const [edges, setEdges] = useEdgesState(initialFlowEdges)
const [selectedNodeId, setSelectedNodeId] = useState(initialFlowNodes[0]?.id ?? "")
const [nodeDrafts, setNodeDrafts] = useState<Record<string, NodeDraft>>(defaultDrafts)
```

### UI State
```typescript
const [paletteSelection, setPaletteSelection] = useState<FlowNodeType>("action")
const [zoomLevel, setZoomLevel] = useState(Math.round(INITIAL_ZOOM * 100))
const [flowInstance, setFlowInstance] = useState<ReactFlowInstance | null>(null)
```

### Flow Identity & Status
```typescript
const [flowId, setFlowId] = useState<string | null>(null)
const [flowName, setFlowName] = useState("Untitled Flow")
const [flowStatus, setFlowStatus] = useState<"draft" | "published">("draft")
const [flowInitError, setFlowInitError] = useState<string | null>(null)
```

### Saving & Publishing
```typescript
const [isSaving, setIsSaving] = useState(false)
const [lastSaved, setLastSaved] = useState<Date | null>(null)
const [isCompiling, setIsCompiling] = useState(false)
const [isPublishing, setIsPublishing] = useState(false)
```

### Flow Library Dialog
```typescript
const [isFlowLibraryOpen, setIsFlowLibraryOpen] = useState(false)
const [isLoadingFlowLibrary, setIsLoadingFlowLibrary] = useState(false)
const [flowLibraryError, setFlowLibraryError] = useState<string | null>(null)
const [availableFlows, setAvailableFlows] = useState<FlowListItem[]>([])
const [loadingFlowId, setLoadingFlowId] = useState<string | null>(null)
```

### Action Node Rows (table editors)
```typescript
const [actionParameterRowsByNode, setActionParameterRowsByNode] = useState<Record<string, ActionParameterRow[]>>({})
const [actionHeaderRowsByNode, setActionHeaderRowsByNode] = useState<Record<string, ActionHeaderRow[]>>({})
```

### History / Undo-Redo
```typescript
const [historyIndex, setHistoryIndex] = useState(0)
const [historySize, setHistorySize] = useState(historyRef.current.length)
```

### Refs (non-reactive, mutable)
```typescript
const nodeIdCounter = useRef(initialFlowNodes.length + 1)   // auto-increment for new node IDs
const isRestoringRef = useRef(false)                         // suppresses history recording during restore
const skipHistoryRef = useRef(false)                         // suppresses history on selection-only changes
const hasMountedRef = useRef(false)                          // prevents duplicate init on StrictMode
const historyRef = useRef<FlowSnapshot[]>([...])             // full undo/redo stack
const historyIndexRef = useRef(0)                            // current position in stack
const autosaveTimeoutRef = useRef<NodeJS.Timeout | null>(null)  // debounce timer handle
```

### Memoized / Derived Values
```typescript
const nodesById = useMemo(() => nodes indexed by id, [nodes])
const selectedNode   = nodesById[selectedNodeId] ?? nodes[0]
const activeDraft    = selectedNode ? nodeDrafts[selectedNode.id] : undefined

const nodeTypes      = useMemo(() => ({ flowNode: FlowNodeCard }), [removeNode])
const edgeTypes      = useMemo(() => ({ flowEdge: FlowEdgeRenderer }), [])
const defaultEdgeOptions = useMemo(() => defaultEdgeStyle, [])
```

---

## 6. EVENT HANDLERS & INTERACTIONS

### Connection Handling
```typescript
const handleConnect = (connection: Connection) => {
  // 1. Validates source/target node types via isConnectionAllowedByNodeTypes
  // 2. Checks for cycles via wouldCreateDirectedCycle
  // 3. Determines edge label from outputLabelsByType
  // 4. Builds unique edge ID: `e-${sourceId}-${handle}-${targetId}`
  // 5. Applies defaultEdgeStyle, sets label
  // 6. Calls addEdge to update edges state
}
```

### Node Operations
```typescript
const addNode = (type: FlowNodeType, position: { x: number; y: number }) => {
  // Creates ID: node-${type}-${counter++}
  // Builds FlowNodeData from type
  // Calls setNodes to add
  // Initializes NodeDraft in nodeDrafts
  // For action nodes: parses api_parameters/request_headers into row arrays
}

const removeNode = (nodeId: string) => {
  // Guards: cannot delete "brain" or "start" nodes
  // Removes node from nodes state
  // Removes all edges connected to that node
  // Cleans up: nodeDrafts, actionParameterRowsByNode, actionHeaderRowsByNode
  // If removed node was selected, selects first remaining node
}

const handlePaletteDragStart = (event: DragEvent, type: FlowNodeType) => {
  // Sets event.dataTransfer.setData("application/x-flow-node", type)
  // Brain and Start nodes: drag is blocked (locked: true)
}
```

### Zoom & Pan
```typescript
const handleZoomIn  = () => flowInstance.zoomTo(clampZoom(currentZoom + 0.1))
const handleZoomOut = () => flowInstance.zoomTo(clampZoom(currentZoom - 0.1))

// In FlowCanvas:
const handleWheel = (event: WheelEvent) => {
  if (event.ctrlKey || event.metaKey) → zoom in/out
  // Regular scroll → pan (handled natively by ReactFlow)
  // Shift + scroll → pan horizontally
}
```

### History Management
```typescript
const handleUndo = () => {
  if (historyIndexRef.current <= 0) return
  isRestoringRef.current = true
  historyIndexRef.current--
  const snapshot = historyRef.current[historyIndexRef.current]
  setNodes(snapshot.nodes)
  setEdges(snapshot.edges)
  setHistoryIndex(historyIndexRef.current)
  isRestoringRef.current = false
}

const handleRedo = () => {
  if (historyIndexRef.current >= historyRef.current.length - 1) return
  isRestoringRef.current = true
  historyIndexRef.current++
  const snapshot = historyRef.current[historyIndexRef.current]
  setNodes(snapshot.nodes)
  setEdges(snapshot.edges)
  setHistoryIndex(historyIndexRef.current)
  isRestoringRef.current = false
}
```

### Flow Persistence
```typescript
const autoSaveFlow = async () => {
  // Debounced: triggered 2 seconds after last change to nodes/edges/nodeDrafts/flowName
  // Calls PUT /api/flows/{flowId}/graph
  // Payload: { name, graph: { nodes, edges }, node_configs: nodeDrafts }
  // Sets isSaving → true during call, false after
  // Updates lastSaved on success
}

const handleSaveFlowJSON = async () => {
  // Manual save — same API call as autoSaveFlow but user-triggered
}

const handleLoadLatestVersion = async () => {
  // Calls GET /api/flows/{flowId}
  // On success calls applyLoadedFlowToCanvas(flow)
}

const applyLoadedFlowToCanvas = (flow: FlowRecord) => {
  // isRestoringRef = true (suppresses history recording)
  // Sets: flowId, flowName, flowStatus
  // Sets: nodes, edges from flow.graph
  // Rebuilds: nodeDrafts from flow.node_configs
  // Rebuilds: actionParameterRowsByNode, actionHeaderRowsByNode by parsing JSON in each action node draft
  // Resets: historyRef, historyIndexRef
  // Selects first node
  // isRestoringRef = false
}
```

### Flow Library
```typescript
const fetchAvailableFlows = async () => {
  // setIsLoadingFlowLibrary(true)
  // GET /api/flows → returns FlowListItem[]
  // setAvailableFlows(list)
}

const handleLoadFlowFromLibrary = async (targetFlowId: string) => {
  // GET /api/flows/{targetFlowId}
  // Calls applyLoadedFlowToCanvas
  // Closes dialog on success
}
```

### Template Loading
```typescript
const handleLoadDebitCardTemplate = () => {
  // Shows browser confirm dialog
  // If confirmed: applies FlowTemplate constant (17-node debit card activation flow)
  // Resets history
  // Alert on completion
}
```

### Compilation & Publishing
```typescript
const handleSaveAndCompile = async () => {
  // setIsCompiling(true)
  // POST /api/flows/{flowId}/brain/compile  → { system_prompt, tokens_used }
  // Updates nodeDrafts[brainNodeId].system_prompt with returned value
  // Alert with tokens_used info
}

const handlePublishFlow = async () => {
  // Step 1: POST /api/flows/{flowId}/validate
  //   → { valid, errors: [{ rule, details, passed }] }
  //   If not valid: shows error list and aborts
  // Step 2: POST /api/flows/{flowId}/publish
  //   → { status, version, published_at, agent_id? }
  // Sets flowStatus = "published"
  // Different success message if agent already existed (update) vs new
}
```

### Node Draft Updates
```typescript
const updateDraft = (field: keyof NodeDraft, value: string) => {
  setNodeDrafts(prev => ({
    ...prev,
    [selectedNode.id]: { ...prev[selectedNode.id], [field]: value }
  }))
}

// API Parameter row CRUD:
const addActionParameterRow    = ()
const updateActionParameterRow = (rowId, field, value)
const removeActionParameterRow = (rowId)
const setActionParameterRows   = (rows) => {
  // Serializes rows → JSON → updates nodeDrafts api_parameters
}

// Request Header row CRUD:
const addActionHeaderRow    = ()
const updateActionHeaderRow = (rowId, field, value)
const removeActionHeaderRow = (rowId)
const setActionHeaderRows   = (rows) => {
  // Serializes rows → JSON → updates nodeDrafts request_headers
}
```

### Selection & Change Handlers
```typescript
const handleNodeSelection  = (nodeId: string) => setSelectedNodeId(nodeId)

const handleNodesChange    = (changes: NodeChange[]) => {
  // If change is selection-only: sets skipHistoryRef = true
  // Calls default onNodesChange
}

const handleEdgesChange    = (changes: EdgeChange[]) => {
  // Same: selection-only changes skip history
}

const handleNodesDelete    = (deletedNodes: FlowNode[]) => {
  // For each deleted node: cleanup drafts and rows
  // Select first remaining node
}
```

---

## 7. COMPONENT HIERARCHY

```
CallFlowDesignerTab
├── ReactFlowProvider                          (wraps entire tab for ReactFlow context)
└── <div className="space-y-6">
    │
    ├── [Top Summary Card]
    │   ├── Flow Name Input (editable inline)
    │   ├── Status Badge ("Draft" | "Published")
    │   ├── Saving Indicator ("Saving..." badge)
    │   ├── Last Saved Timestamp
    │   ├── Description text
    │   ├── Error message display (flowInitError)
    │   ├── Ready/Live indicator
    │   ├── Publish Button (primary CTA)
    │   └── Canvas Stats Grid (4 metrics):
    │       ├── Nodes count
    │       ├── Edges count
    │       ├── Node types used
    │       └── History depth
    │
    ├── [Main Grid — xl:grid-cols-[4fr_1.5fr]]
    │   │
    │   ├── Left Column: Canvas
    │   │   └── Flow Designer Canvas Card
    │   │       ├── Card Header
    │   │       │   ├── Title & Description
    │   │       │   └── Toolbar Row
    │   │       │       ├── "Add Node" button
    │   │       │       ├── "Load Debit Card Demo" button
    │   │       │       ├── Undo Button (disabled at history start)
    │   │       │       ├── Redo Button (disabled at history end)
    │   │       │       ├── Zoom Out Button
    │   │       │       ├── Zoom % Display
    │   │       │       └── Zoom In Button
    │   │       │
    │   │       └── Canvas Container (relative, h-[360px] md:h-[440px] xl:h-[492px])
    │   │           ├── Canvas Overlay (absolute top-2 left-2, z-10)
    │   │           │   ├── Scale Indicator
    │   │           │   ├── Palette Node Buttons (6 draggable buttons)
    │   │           │   │   ├── Brain (locked)
    │   │           │   │   ├── Start (locked)
    │   │           │   │   ├── Action
    │   │           │   │   ├── Message
    │   │           │   │   ├── Decision
    │   │           │   │   └── End
    │   │           │   └── Help Text ("scroll to pan / shift-scroll / ctrl-scroll to zoom")
    │   │           │
    │   │           └── FlowCanvas (ReactFlow host)
    │   │               ├── ReactFlow (main graph)
    │   │               │   ├── FlowNodeCard (per node, custom nodeType="flowNode")
    │   │               │   └── FlowEdgeRenderer (per edge, custom edgeType="flowEdge")
    │   │               ├── Background (variant=dots)
    │   │               ├── MiniMap (bottom-right, custom colors)
    │   │               └── Controls (zoom in/out/fit)
    │   │
    │   └── Right Column: Node Config Panel
    │       └── Config Card (max-h-[560px] overflow-y-auto)
    │           ├── Header: "Node Configuration Panel"
    │           ├── Node Type Badge
    │           └── Scrollable Config Body (conditional by nodeType)
    │               │
    │               ├── [ALL NODES] Basics Section
    │               │   ├── Name Input
    │               │   └── Description Textarea
    │               │
    │               ├── [BRAIN only]
    │               │   ├── System Prompt Textarea (readonly)
    │               │   └── Info box: "Compile to regenerate"
    │               │
    │               ├── [START only]
    │               │   ├── Greeting Message Textarea
    │               │   ├── Locale Input
    │               │   └── Info box
    │               │
    │               ├── [ACTION only]
    │               │   ├── API Endpoint Input
    │               │   ├── HTTP Method Select (GET/POST/PUT/PATCH)
    │               │   ├── Retry Count Input
    │               │   ├── API Parameters Table
    │               │   │   ├── Header row: Key / Value / Optional
    │               │   │   ├── Editable rows (ActionParameterRow[])
    │               │   │   └── "Add Parameter" Button
    │               │   ├── Request Headers Table
    │               │   │   ├── Header row: Key / Value
    │               │   │   ├── Editable rows (ActionHeaderRow[])
    │               │   │   └── "Add Header" Button
    │               │   ├── Auth Connection ID Input
    │               │   ├── Retry Strategy Select (fixed/exponential/linear)
    │               │   ├── Success Condition Input + ConditionBuilder (type="condition")
    │               │   └── Failure Condition Input + ConditionBuilder (type="condition")
    │               │
    │               ├── [MESSAGE only]
    │               │   ├── Agent Message Textarea
    │               │   ├── Capture Key Input
    │               │   └── Info box
    │               │
    │               ├── [DECISION only]
    │               │   ├── Decision Source Input + ConditionBuilder (type="jsonpath")
    │               │   └── YES/NO info box
    │               │
    │               └── [END only]
    │                   ├── Final Message Textarea
    │                   ├── Post Action Input
    │                   └── Info box
    │
    └── [Bottom Grid — grid-cols-1 xl:grid-cols-12]
        │
        ├── Left Column (xl:col-span-7)
        │   ├── Validation Card (ShieldCheck icon)
        │   │   ├── Graph integrity check
        │   │   ├── Serialization check
        │   │   └── Publish gates (2 items)
        │   │
        │   ├── Flow Guarantees Card (Cpu icon)
        │   │   ├── Start Card requirement
        │   │   ├── Decision YES/NO outputs
        │   │   ├── Message next/reprompt outputs
        │   │   ├── End Card multi-branch
        │   │   └── Brain immutable warning
        │   │
        │   ├── API Service Layer Card (Database icon)
        │   │   ├── "Save Flow JSON" Button
        │   │   ├── "Load Latest Version" Button
        │   │   ├── "Load Existing Flow" Button → opens Flow Library Dialog
        │   │   └── "Publish Trigger" Button
        │   │
        │   └── UI Components Card (Wand2 icon)
        │       └── Badge list: Toolbar, Sidebar, Notifications, Modals, Zoom
        │
        └── Right Column (xl:col-span-5)
            └── Flow Compiler Card (Sparkles icon)
                ├── Title: "Flow Compiler (FE)"
                └── Compile pipeline description

    └── [Flow Library Dialog]  (Dialog component)
        ├── DialogHeader: "Flow Library"
        ├── Refresh Button
        ├── Loading / Error states
        └── Scrollable Flow List
            └── Per FlowListItem:
                ├── Name
                ├── Description
                ├── Status Badge (Draft / Published)
                ├── "Current" indicator (if currently loaded)
                ├── Updated timestamp
                └── "Load Flow" Button
```

---

## 8. NODE TYPES — FULL SPECIFICATION TABLE

| Type     | Icon | Color Theme | Shape          | Source Outputs          | Accepts Input From | Singleton | Deletable |
|----------|------|-------------|----------------|-------------------------|--------------------|-----------|-----------|
| Brain    | 🧠   | Violet      | Rounded-24px   | `bind` (→ Start only)   | Nothing            | Yes       | No        |
| Start    | ▶️   | Emerald     | Circle         | `next`                  | Brain only         | Yes       | No        |
| Action   | ⚡   | Sky         | Rounded-2xl    | `success`, `failure`    | Any except End     | No        | Yes       |
| Message  | 💬   | Indigo      | Parallelogram  | `next`, `reprompt`      | Any except End     | No        | Yes       |
| Decision | ❓   | Amber       | Diamond        | `YES`, `NO`             | Any except End     | No        | Yes       |
| End      | ⏹️   | Rose        | Circle         | None                    | Any                | No        | Yes       |

---

## 9. CONNECTION RULES

### `isConnectionAllowedByNodeTypes(sourceType, targetType): boolean`
- End → anything: **BLOCKED**
- Anything → Start (from non-Brain): **BLOCKED**
- Brain → anything except Start: **BLOCKED**
- All other combinations: **ALLOWED**

### `wouldCreateDirectedCycle(edges, sourceId, targetId): boolean`
- Runs DFS from `targetId`, following existing edges
- Returns `true` if `sourceId` is reachable (would create cycle)
- Prevents any cycle formation → enforces DAG structure

---

## 10. DATA PERSISTENCE & API LAYER

### Backend Endpoints (all via `@/lib/api`)

| Method | URL | Purpose | Payload | Response |
|--------|-----|---------|---------|----------|
| POST | `/api/flows` | Create new flow on mount | `{ name, description, graph, node_configs }` | `FlowRecord` |
| GET | `/api/flows` | List all flows for library | — | `FlowListItem[]` |
| GET | `/api/flows/{flowId}` | Load single flow | — | `FlowRecord` |
| PUT | `/api/flows/{flowId}/graph` | Save/autosave | `{ name, graph, node_configs }` | Updated `FlowRecord` |
| POST | `/api/flows/{flowId}/brain/compile` | Compile system prompt | `{}` | `{ system_prompt, tokens_used }` |
| POST | `/api/flows/{flowId}/validate` | Validate before publish | `{}` | `{ valid, errors[] }` |
| POST | `/api/flows/{flowId}/publish` | Publish flow | `{}` | `{ status, version, published_at, agent_id? }` |

### Graph Payload Shape
```json
{
  "name": "string",
  "graph": {
    "nodes": [ /* FlowNode[] — includes position, data, id */ ],
    "edges": [ /* FlowEdge[] — includes source, target, sourceHandle, targetHandle, label */ ]
  },
  "node_configs": {
    "node-brain-1": { /* NodeDraft */ },
    "node-start-2": { /* NodeDraft */ }
  }
}
```

### Autosave Mechanism
- **Trigger:** any change to `nodes`, `edges`, `nodeDrafts`, `flowId`, or `flowName`
- **Debounce:** 2000ms (clears and resets timer on each change)
- **Indicator:** `"Saving..."` badge visible in top summary card
- **Success:** updates `lastSaved` timestamp
- **Skip:** if `flowId` is null (flow not yet created)

---

## 11. UTILITY FUNCTIONS

### Parameter/Header Parsing

```typescript
parseApiParametersToRows(raw: string): ActionParameterRow[]
// Parses JSON string like:
// { "key": { "value": "val", "optional": true } }
// into ActionParameterRow array for table editing

serializeApiParametersFromRows(rows: ActionParameterRow[]): string
// Reverse: rows → JSON string with optional metadata preserved

parseRequestHeadersToRows(raw: string): ActionHeaderRow[]
// Parses header JSON into { id, key, value } rows
// Handles special forms: { secret_id: "..." } and { variable_name: "..." }

serializeRequestHeadersFromRows(rows: ActionHeaderRow[]): string
// Serializes header rows back to JSON
// Detects secret_id / variable_name patterns and restores object structure
```

### Graph Utilities

```typescript
isConnectionAllowedByNodeTypes(sourceType: FlowNodeType, targetType: FlowNodeType): boolean
wouldCreateDirectedCycle(edges: FlowEdge[], sourceId: string, targetId: string): boolean

cloneFlowSnapshot(nodes: FlowNode[], edges: FlowEdge[]): FlowSnapshot
// Uses structuredClone if available, otherwise JSON.parse(JSON.stringify(...))

clampZoom(value: number): number
// Math.min(MAX_ZOOM, Math.max(MIN_ZOOM, value))

syncCountersFromLoadedNodes(nodes: FlowNode[]): void
// Parses node IDs (format: node-{type}-{N}) and sets nodeIdCounter.current
// to max N + 1 to prevent ID collisions after loading
```

### Draft Utilities

```typescript
cloneDraft(draft: NodeDraft): NodeDraft
// Deep clone via structuredClone / JSON fallback

createNodeDraft(type: FlowNodeType, title: string, description: string): NodeDraft
// Creates fresh NodeDraft populated with defaults from baseDraftByType

createTemplateDraft(type, title, description, overrides): NodeDraft
// Same as above but merges overrides object (used by demo template)
```

---

## 12. SUB-COMPONENTS

### `FlowNodeCard` (custom ReactFlow node)

**Props:**
```typescript
interface FlowNodeCardProps extends NodeProps<FlowNodeData> {
  onDelete: (nodeId: string) => void
}
```

**Rendered Structure:**
```
<div>  ← outer positioning wrapper (selected: ring-2 ring-indigo-500)
  <div>  ← background shape (nodeShapeStyles + nodeTypeStyles + nodeFrameStyles)
    <button>  ← delete button (hidden for brain/start, top-right on hover)
      <Trash2 />
    </button>
    <span>  ← label text (8px, bold, white, centered)
      {data.title}
    </span>
  </div>
  {/* Handles — rendered per nodeHandlesByType definition */}
  {handles.map(h => (
    <Handle
      key={h.id}
      id={h.id}
      type={h.type}
      position={h.position}
      style={h.style}       ← 9px target / 7px source, white border, black fill
    />
    {h.label && <span style={h.labelStyle}>{h.label}</span>}
  ))}
</div>
```

---

### `FlowEdgeRenderer` (custom ReactFlow edge)

**Props:** Standard `EdgeProps` from `@xyflow/react`

**Rendering pipeline:**
1. Calls `getSmoothStepPath` with source/target positions and handles
2. Renders `<BaseEdge>` twice:
   - **Back edge:** same path, `strokeWidth + 2.2`, white, `opacity: 0.95` (outline effect)
   - **Front edge:** actual stroke color, actual strokeWidth, with `markerEnd` arrow

---

### `FlowCanvas` (ReactFlow host)

**Props:**
```typescript
interface FlowCanvasProps {
  nodes: FlowNode[]
  edges: FlowEdge[]
  nodeTypes: Record<string, ComponentType<NodeProps>>
  edgeTypes: Record<string, ComponentType<EdgeProps>>
  onNodesChange: OnNodesChange<FlowNodeData>
  onEdgesChange: OnEdgesChange
  onConnect: (connection: Connection) => void
  onNodeSelect: (nodeId: string) => void
  onNodesDelete: (nodes: FlowNode[]) => void
  onAddNode: (type: FlowNodeType, position: { x: number; y: number }) => void
  onZoomChange: (zoom: number) => void
  defaultEdgeOptions: Partial<FlowEdge>
  onInit: (instance: ReactFlowInstance) => void
  initialZoom: number
}
```

**ReactFlow Configuration:**
```typescript
fitView={true}
minZoom={0.4}
maxZoom={1.6}
panOnScroll={true}
panOnScrollMode="free"
zoomOnScroll={false}
zoomOnPinch={true}
panOnDrag={true}
deleteKeyCode={["Backspace", "Delete"]}
edgesUpdatable={true}
edgesFocusable={true}
proOptions={{ hideAttribution: true }}
```

**Internal Handlers:**
- `handleInit`: calls `flowInstance.zoomTo(initialZoom)` then `onInit(instance)`
- `handleDrop`: reads `"application/x-flow-node"` from dataTransfer, calls `onAddNode` with screen→flow coords
- `handleWheel`: Ctrl/Cmd+wheel → zoom; else → pan
- `handleKeyDown`: Backspace/Delete → removes selected nodes/edges
- `onDragOver`: `event.preventDefault(); event.dataTransfer.dropEffect = "copy"`
- `onPointerDown`: focuses the canvas div for keyboard events

---

### `ConditionBuilder` (inline condition/JSONPath helper)

**Props:**
```typescript
interface ConditionBuilderProps {
  value: string
  onChange: (value: string) => void
  type: "condition" | "jsonpath"
}
```

**Trigger:** Wand2 icon button → opens dropdown

**Condition mode** (`type="condition"`):
- Field input: e.g., `status`
- Operator dropdown: `===`, `!==`, `>`, `<`, `>=`, `<=`
- Compare value input: e.g., `200`
- Logic operator toggle: `&&`, `||`
- Builds string: `status === 200`

**JSONPath mode** (`type="jsonpath"`):
- Quick-insert templates:
  - `api_response.success`
  - `api_response.data.eligible`
  - `llm_output.decision`
- Custom path input for arbitrary expression

---

## 13. ROUTES & NAVIGATION

**File:** `frontend/app/page.tsx`

**Full Main Navigation Order:**
```
1. Control Panel      — icon: Headphones
2. Call History       — icon: Phone
3. Analytics          — icon: BarChart3
4. Reports            — icon: ClipboardList
5. Actions            — icon: ListTodo
6. Call Flow Designer — icon: Workflow    ← THIS TAB
7. Customers          — icon: Users
8. Campaigns          — icon: Megaphone
9. Settings           — icon: Settings
10. Users             — icon: UserCog (admin/manager roles only)
```

**Sidebar Behavior on Tab Switch:**
- Switching TO `"flow"` tab: sidebar auto-collapses (more canvas space)
- Switching AWAY from `"flow"` tab: sidebar returns to its previous state

**Render Condition:**
```tsx
{activeTab === "flow" && <CallFlowDesignerTab />}
```

---

## 14. CSS CLASSES & STYLING PATTERNS

### Layout
```
Main grid:   grid-cols-1 xl:grid-cols-[minmax(0,4fr)_minmax(0,1.5fr)]
Bottom grid: grid-cols-1 xl:grid-cols-12
Bottom left: xl:col-span-7
Bottom right: xl:col-span-5
Info cards:  md:grid-cols-2
```

### Canvas
```
Height:     h-[360px] md:h-[440px] xl:h-[492px]
Config:     max-h-[560px] overflow-y-auto
```

### Cards
```
bg-white border-slate-300 rounded-3xl
hover: -translate-y-0.5, border/shadow change
Gradient variants: emerald, sky, amber, indigo themed
```

### Buttons
```
Primary:   bg-gradient-to-r from-indigo-600 to-sky-500 hover:from-indigo-700 hover:to-sky-600 text-white
Secondary: variant="outline" with styled borders
Sizes:     h-7 / h-8 / h-9 / h-10 depending on context
```

### Inputs
```
h-9 bg-white border-slate-200 text-sm
focus: ring-2 ring-indigo-500/20
```

### Badges
```
Node types: specific color schemes (violet/emerald/sky/indigo/amber/rose)
Size:       text-[10px] with border
```

### Typography
```
Large heading:  text-base font-semibold
Body:           text-sm
Small labels:   text-[11px] / text-[12px]
Tiny:           text-[9px] / text-[8px]  (node labels)
Monospace:      font-mono  (for values/IDs)
Tracking:       tracking-tight / tracking-[0.2em] (for uppercase labels)
```

---

## 15. HISTORY SYSTEM (Undo/Redo) — DETAILED

- **Storage:** `historyRef.current: FlowSnapshot[]` — array of `{ nodes, edges }` snapshots
- **Pointer:** `historyIndexRef.current` — index of current position in array
- **Recording trigger:** `useEffect` on `[nodes, edges]` changes
- **Skip conditions:**
  - `isRestoringRef.current === true` (during undo/redo restore)
  - `skipHistoryRef.current === true` (selection-only changes)
- **On record:** deep clone snapshot, slice history to current index (truncates redo branch), push new snapshot
- **Undo:** decrement pointer, restore snapshot at new index
- **Redo:** increment pointer, restore snapshot at new index
- **UI:** Undo/Redo buttons disabled when at boundaries

---

## 16. VALIDATION SYSTEM

### `POST /api/flows/{flowId}/validate` Response Shape
```typescript
{
  valid: boolean,
  errors: Array<{
    rule: string      // e.g. "brain_connected"
    details: string   // human-readable explanation
    passed: boolean
  }>
}
```

### UI Validation Panel (Validation Card)
- **Graph integrity:** checks node/edge data completeness
- **Serialization:** confirms nodes/edges serialize to valid JSON
- **Publish gates (2):**
  1. Brain node must have a compiled system prompt
  2. All nodes must be reachable from Start

---

## 17. KEY FEATURES SUMMARY

1. **Visual Node Editor** — drag-and-drop 6 node types, connect with typed edges, real-time validation
2. **Per-Node Configuration Panel** — type-specific fields on right sidebar, live-updating
3. **API Integration Builder** — parameters table, headers table, method/endpoint/retry/auth configuration
4. **Condition Builder Widget** — GUI helper for JS-like conditions and JSONPath expressions
5. **Full Undo/Redo** — snapshot-based history, selection-only changes excluded
6. **Autosave** — debounced 2s, visible saving indicator, last-saved timestamp
7. **Flow Library Dialog** — browse, load, and switch between saved flows
8. **Demo Template** — one-click load of 17-node Debit Card Activation flow
9. **Compile Pipeline** — sends flow to backend → OpenAI generates brain system prompt
10. **Publish Pipeline** — validate → compile → create/update ElevenLabs agent
11. **Zoom & Pan** — wheel pan, Ctrl+scroll zoom, button zoom, MiniMap, zoom % display
12. **Keyboard Support** — Backspace/Delete removes selected nodes/edges
13. **Cycle Prevention** — DFS-based guard prevents circular flows (enforces DAG)
14. **Singleton Guards** — Brain and Start cannot be deleted or added twice
15. **Responsive Layout** — adapts to screen width, sidebar collapses on flow tab
16. **Status Tracking** — "Draft" / "Published" states persisted per flow
