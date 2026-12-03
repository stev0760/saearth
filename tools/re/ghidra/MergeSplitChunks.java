// The 1.0 US exe has many functions split into pieces joined by plain jumps: a named
// function jumps to a few instructions elsewhere, which jump back. Ghidra reads such a
// named function as a thunk (or the jump as a tail call) and makes each piece its own
// unnamed function, so the decompiler shows a stub. This joins them: for every named
// function (one labeled by ApplyNames), a thunk to an unnamed function, or a jump to the
// start of one, whose only incoming flow is that jump, is made a plain branch; the unnamed
// function is removed and the named function's body is recomputed by following its flow.
// Repeats until nothing changes. Run after ApplyNames.
// Usage (headless): -postScript MergeSplitChunks.java
//@category SAEarth
import ghidra.app.cmd.function.CreateFunctionCmd;
import ghidra.app.script.GhidraScript;
import ghidra.program.model.address.Address;
import ghidra.program.model.address.AddressSetView;
import ghidra.program.model.listing.FlowOverride;
import ghidra.program.model.listing.Function;
import ghidra.program.model.listing.FunctionManager;
import ghidra.program.model.listing.Instruction;
import ghidra.program.model.listing.InstructionIterator;
import ghidra.program.model.symbol.FlowType;
import ghidra.program.model.symbol.Reference;
import ghidra.program.model.symbol.SourceType;
import java.util.ArrayList;
import java.util.List;

public class MergeSplitChunks extends GhidraScript {
    private int flowRefs(Address a) {
        int n = 0;
        for (Reference r : getReferencesTo(a)) {
            if (r.getReferenceType().isFlow()) n++;
        }
        return n;
    }

    private boolean isPiece(Function g, Function owner) {
        return g != null && !g.equals(owner) && g.getSymbol().getSource() == SourceType.DEFAULT
                && flowRefs(g.getEntryPoint()) == 1;
    }

    @Override
    public void run() throws Exception {
        FunctionManager fm = currentProgram.getFunctionManager();
        int joined = 0, unthunked = 0, overlaps = 0, passes = 0;
        boolean changed = true;
        while (changed && passes < 30 && !monitor.isCancelled()) {
            changed = false;
            passes++;
            List<Function> roots = new ArrayList<>();
            for (Function f : fm.getFunctions(true)) {
                if (f.getSymbol().getSource() != SourceType.DEFAULT) roots.add(f);
            }
            for (Function f : roots) {
                boolean grew = false;
                if (f.isThunk()) {
                    Function t = f.getThunkedFunction(false);
                    if (!isPiece(t, f)) continue;
                    f.setThunkedFunction(null);
                    unthunked++;
                }
                List<Instruction> jumps = new ArrayList<>();
                InstructionIterator it = currentProgram.getListing().getInstructions(f.getBody(), true);
                while (it.hasNext()) {
                    Instruction ins = it.next();
                    if (ins.getMnemonicString().startsWith("CALL")) continue;
                    FlowType ft = ins.getFlowType();
                    if (ft.isJump() || ft.isCall()) jumps.add(ins);
                }
                for (Instruction ins : jumps) {
                    Address[] flows = ins.getFlows();
                    if (flows.length != 1) continue;
                    Function g = fm.getFunctionAt(flows[0]);
                    if (!isPiece(g, f)) continue;
                    if (ins.getFlowType().isCall()) ins.setFlowOverride(FlowOverride.BRANCH);
                    if (fm.removeFunction(g.getEntryPoint())) {
                        joined++;
                        grew = true;
                    }
                }
                if (grew) {
                    AddressSetView body = CreateFunctionCmd.getFunctionBody(currentProgram, f.getEntryPoint(), monitor);
                    try {
                        f.setBody(body);
                        changed = true;
                    } catch (Exception e) {
                        overlaps++;
                        println("body of " + f.getName(true) + " overlaps another function: " + e.getMessage());
                    }
                }
            }
            println("pass " + passes + ": " + joined + " pieces joined so far");
        }
        println("joined " + joined + " pieces into named functions in " + passes + " passes (" + unthunked
                + " named stubs no longer thunks; " + overlaps + " bodies left as they were after an overlap)");
    }
}
