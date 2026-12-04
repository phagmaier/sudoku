import generator.SudokuGenerator;
import generator.SudokuGeneratorFactory;
import java.lang.reflect.Field;
import java.util.ArrayList;
import java.util.Comparator;
import java.util.EnumSet;
import java.util.List;
import java.util.Random;
import java.util.StringJoiner;
import solver.SudokuSolver;
import solver.SudokuSolverFactory;
import solver.SudokuStepFinder;
import sudoku.Candidate;
import sudoku.ClipboardMode;
import sudoku.DifficultyType;
import sudoku.Options;
import sudoku.SolutionStep;
import sudoku.SolutionType;
import sudoku.StepConfig;
import sudoku.Sudoku2;

public final class HodokuWorker {
    private static final EnumSet<SolutionType> EXCLUDED = EnumSet.of(
            SolutionType.BRUTE_FORCE, SolutionType.TEMPLATE_SET, SolutionType.TEMPLATE_DEL);
    private static final int BASIC_FISH = 0;
    private static final int FRANKEN_FISH = 1;
    private static final int MUTANT_FISH = 2;
    private static final int SOLVER_ALS_CHAIN_LENGTH = 50;

    private static void loadProfile() {
        Options.resetAll();
        for (StepConfig step : Options.getInstance().solverSteps) {
            if (EXCLUDED.contains(step.getType())) {
                step.setEnabled(false);
            }
        }
    }

    public static void main(String[] args) {
        try {
            run(args);
            System.out.println("DONE");
        } catch (ReflectiveOperationException | RuntimeException failure) {
            failure.printStackTrace(System.err);
            System.exit(1);
        }
        System.exit(0);
    }

    private static void run(String[] args) throws ReflectiveOperationException {
        loadProfile();
        var techniques = new StringJoiner("\t", "T\t", "");
        for (SolutionType type : SolutionType.values()) {
            var config = type.getStepConfig();
            if (config != null && config.isEnabled()) {
                techniques.add(type.name());
            }
        }
        System.out.println(techniques);
        var solver = SudokuSolverFactory.getDefaultSolverInstance();
        switch (args[0]) {
            case "hint" -> {
                var grid = new Sudoku2();
                grid.setSudoku(args[1], false);
                String board = args[2];
                for (int cell = 0; cell < board.length(); cell++) {
                    int digit = board.charAt(cell) - '0';
                    if (digit != 0 && grid.getValue(cell) == 0) {
                        grid.setCell(cell / 9, cell % 9, digit, false);
                    }
                }
                hint(solver, grid, args.length > 3 ? args[3] : "");
            }
            case "rate" -> {
                var grid = new Sudoku2();
                grid.setSudoku(args[1], false);
                rate(solver, grid, null);
            }
            case "generate" -> {
                var tier = DifficultyType.valueOf(args[1]);
                int remaining = Integer.parseInt(args[2]);
                int attempts = Integer.parseInt(args[3]);
                long seed = Long.parseLong(args[4]);
                var generator = SudokuGeneratorFactory.getDefaultGeneratorInstance();
                seedGenerator(generator, seed);
                for (int attempt = 0; remaining > 0 && attempt < attempts; attempt++) {
                    if (rate(solver, generator.generateSudoku(false), tier)) {
                        remaining--;
                    }
                }
            }
            default -> throw new IllegalArgumentException(args[0]);
        }
    }

    private static void hint(SudokuSolver solver, Sudoku2 grid, String exclusions) {
        if (grid.isSolved()) {
            return;
        }
        var finder = solver.getStepFinder();
        finder.setSudoku(grid);
        SolutionStep elimination = null;
        var hiddenTechniques = new ArrayList<SolutionType>();
        List<SolutionStep> forcingChains = List.of();
        List<SolutionStep> forcingNets = List.of();
        for (StepConfig config : Options.getInstance().solverSteps) {
            var type = config.getType();
            if (!config.isEnabled() || type == SolutionType.GIVE_UP || type == SolutionType.INCOMPLETE) {
                continue;
            }
            var step = switch (type) {
                case FORCING_CHAIN -> firstForcingStep(forcingChains = finder.getAllForcingChains(grid));
                case FORCING_NET -> firstForcingStep(forcingNets = finder.getAllForcingNets(grid));
                default -> finder.getStep(type);
            };
            if (step == null) {
                continue;
            }
            if (isPlacement(step)) {
                printStep(solver, grid, step);
                return;
            }
            if (elimination == null) {
                if (hasVisibleElimination(step, grid, exclusions)) {
                    elimination = step;
                } else if (!exclusions.isEmpty()) {
                    hiddenTechniques.add(type);
                }
            }
        }
        if (elimination != null) {
            printStep(solver, grid, elimination);
            return;
        }
        for (var type : hiddenTechniques) {
            var alternatives = switch (type) {
                case FORCING_CHAIN -> forcingChains;
                case FORCING_NET -> forcingNets;
                default -> alternateSteps(finder, grid, type);
            };
            for (var step : alternatives) {
                if (hintTechnique(step.getType()) == type && hasVisibleElimination(step, grid, exclusions)) {
                    printStep(solver, grid, step);
                    return;
                }
            }
        }
    }

    private static List<SolutionStep> alternateSteps(SudokuStepFinder finder, Sudoku2 grid, SolutionType type) {
        if (type.isFish()) {
            return alternateFishes(finder, grid, type);
        }
        return switch (type) {
            case HIDDEN_PAIR, HIDDEN_TRIPLE, HIDDEN_QUADRUPLE -> finder.findAllHiddenXle(grid);
            case NAKED_PAIR, NAKED_TRIPLE, NAKED_QUADRUPLE, LOCKED_PAIR, LOCKED_TRIPLE -> finder.findAllNakedXle(grid);
            case LOCKED_CANDIDATES_1, LOCKED_CANDIDATES_2 -> finder.findAllLockedCandidates(grid);
            case SKYSCRAPER -> finder.findAllSkyScrapers(grid);
            case TWO_STRING_KITE -> finder.findAllTwoStringKites(grid);
            case EMPTY_RECTANGLE -> finder.findAllEmptyRectangles(grid);
            case UNIQUENESS_1, UNIQUENESS_2, UNIQUENESS_3, UNIQUENESS_4, UNIQUENESS_5, UNIQUENESS_6,
                    HIDDEN_RECTANGLE, AVOIDABLE_RECTANGLE_1, AVOIDABLE_RECTANGLE_2 -> finder.getAllUniqueness(grid);
            case XY_WING, XYZ_WING, W_WING -> finder.getAllWings(grid);
            case SIMPLE_COLORS -> finder.findAllSimpleColors(grid);
            case MULTI_COLORS -> finder.findAllMultiColors(grid);
            case TURBOT_FISH, X_CHAIN, XY_CHAIN, REMOTE_PAIR -> finder.getAllChains(grid);
            case NICE_LOOP -> finder.getAllNiceLoops(grid);
            case GROUPED_NICE_LOOP -> finder.getAllGroupedNiceLoops(grid);
            case SUE_DE_COQ -> finder.getAllSueDeCoqs(grid);
            case ALS_XZ, ALS_XY_WING, ALS_XY_CHAIN -> alternateAlses(finder, grid, type);
            default -> List.of();
        };
    }

    private static SolutionType hintTechnique(SolutionType type) {
        return switch (type) {
            case DUAL_TWO_STRING_KITE -> SolutionType.TWO_STRING_KITE;
            case DUAL_EMPTY_RECTANGLE -> SolutionType.EMPTY_RECTANGLE;
            case SIMPLE_COLORS_TRAP, SIMPLE_COLORS_WRAP -> SolutionType.SIMPLE_COLORS;
            case MULTI_COLORS_1, MULTI_COLORS_2 -> SolutionType.MULTI_COLORS;
            case CONTINUOUS_NICE_LOOP, DISCONTINUOUS_NICE_LOOP, AIC -> SolutionType.NICE_LOOP;
            case GROUPED_CONTINUOUS_NICE_LOOP, GROUPED_DISCONTINUOUS_NICE_LOOP, GROUPED_AIC ->
                    SolutionType.GROUPED_NICE_LOOP;
            case FORCING_CHAIN_CONTRADICTION, FORCING_CHAIN_VERITY -> SolutionType.FORCING_CHAIN;
            case FORCING_NET_CONTRADICTION, FORCING_NET_VERITY -> SolutionType.FORCING_NET;
            default -> type;
        };
    }

    private static List<SolutionStep> alternateAlses(SudokuStepFinder finder, Sudoku2 grid, SolutionType type) {
        var options = Options.getInstance();
        int maxChainLength = options.getAllStepsAlsChainLength();
        options.setAllStepsAlsChainLength(SOLVER_ALS_CHAIN_LENGTH);
        try {
            return finder.getAllAlses(grid,
                    type == SolutionType.ALS_XZ, type == SolutionType.ALS_XY_WING, type == SolutionType.ALS_XY_CHAIN);
        } finally {
            options.setAllStepsAlsChainLength(maxChainLength);
        }
    }

    private static List<SolutionStep> alternateFishes(SudokuStepFinder finder, Sudoku2 grid, SolutionType type) {
        int size = type.getFishSize();
        int shape = type.isBasicFish() ? BASIC_FISH : type.isFrankenFish() ? FRANKEN_FISH : MUTANT_FISH;
        var options = Options.getInstance();
        boolean onlyOneFish = options.isOnlyOneFishPerStep();
        options.setOnlyOneFishPerStep(false);
        try {
            return finder.getAllFishes(grid, size, size, options.getMaxFins(), options.getMaxEndoFins(),
                    null, -1, shape);
        } finally {
            options.setOnlyOneFishPerStep(onlyOneFish);
        }
    }

    private static SolutionStep firstForcingStep(List<SolutionStep> steps) {
        return steps.stream().filter(HodokuWorker::isPlacement)
                .min(Comparator.comparingInt(SolutionStep::getChainLength))
                .orElse(steps.isEmpty() ? null : steps.getFirst());
    }

    private static boolean isPlacement(SolutionStep step) {
        return step.getCandidatesToDelete().isEmpty() && !step.getValues().isEmpty();
    }

    private static boolean hasVisibleElimination(SolutionStep step, Sudoku2 grid, String exclusions) {
        return step.getCandidatesToDelete().stream().anyMatch(candidate ->
                grid.isCandidate(candidate.getIndex(), candidate.getValue())
                && (exclusions.isEmpty() || !isExcluded(exclusions, candidate)));
    }

    private static boolean isExcluded(String exclusions, Candidate candidate) {
        int start = 3 * candidate.getIndex();
        int mask = Integer.parseInt(exclusions, start, start + 3, 16);
        return (mask & (1 << (candidate.getValue() - 1))) != 0;
    }

    private static void seedGenerator(SudokuGenerator generator, long seed) throws ReflectiveOperationException {
        Field random = SudokuGenerator.class.getDeclaredField("rand");
        random.setAccessible(true);
        ((Random) random.get(generator)).setSeed(seed);
    }

    private static boolean rate(SudokuSolver solver, Sudoku2 givens, DifficultyType requested) {
        var solved = givens.clone();
        solver.setSudoku(solved);
        if (!solver.solve() || solver.getSteps().isEmpty()) {
            return false;
        }
        var tier = solver.getLevel().getType();
        if (requested != null && tier != requested) {
            return false;
        }
        System.out.printf("R\t%s\t%s\t%d\t%s%n", givens.getSudoku(ClipboardMode.CLUES_ONLY).replace('.', '0'),
                tier.name(), solver.getScore(), solved.getSudoku(ClipboardMode.VALUES_ONLY));
        for (SolutionStep step : solver.getSteps()) {
            printStep(solver, givens, step);
        }
        return true;
    }

    private static void printStep(SudokuSolver solver, Sudoku2 grid, SolutionStep step) {
        int[] before = grid.getValues().clone();
        var eliminations = new StringJoiner(",");
        for (Candidate candidate : step.getCandidatesToDelete().stream().distinct().toList()) {
            int cell = candidate.getIndex();
            int digit = candidate.getValue();
            if (grid.isCandidate(cell, digit)) {
                eliminations.add(cell + ":" + digit);
            }
        }
        solver.doStep(grid, step);
        var placements = new StringJoiner(",");
        for (int cell = 0; cell < before.length; cell++) {
            if (before[cell] != grid.getValue(cell)) {
                placements.add(cell + ":" + grid.getValue(cell));
            }
        }
        System.out.printf("S\t%s\t%s\t%s%n", step.getType().name(), placements, eliminations);
    }
}
