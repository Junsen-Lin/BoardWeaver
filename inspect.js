// CLI invoke body. The caller opens an isolated copy and owns the session.
const {kind} = __CLI__.args;
const sch = kind === 'sch';
const delay = ms => new Promise(r => setTimeout(r, ms));
const control = eda.dmt_EditorControl;
if (!await eda.dmt_Project.waitForReady(undefined, 30000)) throw Error('project not ready');
const boards = await eda.dmt_Board.getAllBoardsInfo();
const pages = await eda.dmt_Schematic.getAllSchematicPagesInfo();
if (boards.length !== 1 || pages.length !== 1) throw Error('expected one board and one page');
const id = sch ? pages[0].uuid : boards[0].pcb.uuid;
const tab = await control.openDocument(id);
if (!tab || !await control.waitForDocumentReady(tab, 30000)) throw Error('document not ready');
await delay(5000);

const components = sch ? eda.sch_PrimitiveComponent : eda.pcb_PrimitiveComponent;
const parts = [];
for (const c of await components.getAll()) {
    const pins = await c.getAllPins();
    parts.push({
        ref: c.getState_Designator(),
        footprint: c.getState_Footprint()?.name,
        value: c.getState_OtherProperty()?.Value,
        name: c.getState_Name(),
        pins: pins.map(p => sch ? [p.getState_PinNumber(), null] : [p.getState_PadNumber(), p.getState_Net()]),
    });
}
const m = sch ? eda.sch_ManufactureData : eda.pcb_ManufactureData;
const net = await m.getNetlistFile(kind + '.net', 'PADS');
const drc = sch ? await eda.sch_Drc.check(true, false, true) : await eda.pcb_Drc.checkDetailed();
await control.zoomToAllPrimitives(tab);
await delay(700);
const preview = sch ? await m.getPngFile('sch.png', {width:1600})
                    : await control.getCurrentRenderedAreaImage(tab);
const image = await new Promise((resolve, reject) => {
    const reader = new FileReader();
    reader.onload = () => resolve(reader.result);
    reader.onerror = reject;
    reader.readAsDataURL(preview);
});
return {id, parts, net: await net.text(), drc, image};
