# Quarkus testing snippets (adapt to the project's style)

## API test (Dev Services provides the database)
```java
@QuarkusTest
class OrderResourceTest {

    @Test
    void createsOrder() {                       // AC1
        given().contentType(ContentType.JSON)
               .body("""
                     {"customerId": 7, "items": [{"sku": "A1", "qty": 2}]}""")
        .when().post("/orders")
        .then().statusCode(201)
               .body("items.size()", is(1));
    }

    @Test
    void returns400WhenItemsAreEmpty() {        // AC2
        given().contentType(ContentType.JSON).body("{\"customerId\": 7, \"items\": []}")
        .when().post("/orders")
        .then().statusCode(400);
    }
}
```

## Mocking a collaborator
```java
@QuarkusTest
class CheckoutResourceTest {
    @InjectMock PaymentGateway gateway;         // gateway must be @ApplicationScoped

    @Test
    void returns502WhenPaymentFails() {         // AC3
        Mockito.when(gateway.charge(any())).thenThrow(new GatewayException("down"));
        given().contentType(ContentType.JSON).body("{\"orderId\": 1}")
        .when().post("/checkout")
        .then().statusCode(502);
    }
}
```

## Transactional test data
```java
@QuarkusTest
class OrderRepositoryTest {
    @Inject OrderRepository repository;

    @Test
    @TestTransaction                            // rolled back after the test
    void findsOpenOrders() {
        repository.persist(new Order(/* ... */));
        assertThat(repository.findOpen()).hasSize(1);
    }
}
```

## Unit test (no Quarkus boot — fastest)
```java
class PriceCalculatorTest {
    @Test
    void appliesDiscountAboveThreshold() {      // AC4
        assertThat(new PriceCalculator().total(List.of(item(100), item(50)))).isEqualByComparingTo("135.00");
    }
}
```

## Layer rules (ArchUnit)
```java
@AnalyzeClasses(packages = "com.example.orders", importOptions = ImportOption.DoNotIncludeTests.class)
class ArchitectureTest {
    @ArchTest
    static final ArchRule layers = layeredArchitecture().consideringAllDependencies()
        .layer("Domain").definedBy("..domain..")
        .layer("Application").definedBy("..application..")
        .layer("Adapters").definedBy("..adapter..")
        .whereLayer("Adapters").mayNotBeAccessedByAnyLayer()
        .whereLayer("Application").mayOnlyBeAccessedByLayers("Adapters")
        .whereLayer("Domain").mayOnlyBeAccessedByLayers("Application", "Adapters");

    @ArchTest
    static final ArchRule domainHasNoFramework = noClasses().that().resideInAPackage("..domain..")
        .should().dependOnClassesThat().resideInAnyPackage("io.quarkus..", "jakarta..", "org.hibernate..");
}
```

## Shared test resources
A `QuarkusTestResourceLifecycleManager` with `scope = GLOBAL` (database, broker emulator, mail catcher, fake identity provider) serves every test class: it exposes `clear()`/`reset()` and each test class calls it in `@BeforeEach`, so a test that failed mid-way (identity stopped, message in flight) doesn't break the next ones. Clearing a queue = purge, not receive + delete: a message in flight is invisible to receive. Test doubles that hold calls wait with a bound (`assertThat(latch.await(10, SECONDS)).isTrue()`), so a broken test fails instead of hanging the CI job.

## Filter reads the resource method itself (native)
```java
@ArchTest
static final ArchRule filtersReadTheResourceMethod = methods()
        .that().areAnnotatedWith(ServerRequestFilter.class).or().areAnnotatedWith(ServerResponseFilter.class)
        .and(DescribedPredicate.describe("take a ResourceInfo", (JavaMethod m) -> m.getRawParameterTypes().stream()
                .anyMatch(type -> type.isEquivalentTo(ResourceInfo.class))))
        .should(ArchConditions.have(DescribedPredicate.describe("a call to ResourceInfo.getResourceMethod()",
                (JavaMethod m) -> m.getMethodCallsFromSelf().stream()
                        .anyMatch(call -> call.getName().equals("getResourceMethod")
                                && call.getTargetOwner().isEquivalentTo(ResourceInfo.class)))))
        .allowEmptyShould(true);
```
A project with several ArchUnit rules exposes one composite (`CompositeArchRule.of(a).and(b)…`) that each service runs from a single `@ArchTest`, so a new rule reaches every service without editing them.

## Startup IT (the service must not start)
```java
class ShortVisibilityStartupIT {
    @RegisterExtension
    static final QuarkusUnitTest APP = new QuarkusUnitTest()
            .withApplicationRoot(jar -> jar.addClasses(ConsumerConfig.class, StartupChecks.class,
                    HandlerRegistry.class, Handler.class, NoticeHandler.class))
            .overrideConfigKey("app.poll.visibility-timeout", "3m")
            .assertException(failure -> assertThat(failure).hasStackTraceContaining("app.poll.visibility-timeout"));

    @Test
    void serviceDoesNotStart() {}
}
```
- Add to the application root every type the beans' signatures use (interfaces included): one left on the classpath loads in another class loader (`LinkageError`, `IllegalAccessError` on a client proxy).
- A bean declared in the IT is also discovered by the module's `@QuarkusTest` app: scope it with `@IfBuildProperty(name = "test.app", stringValue = "<this IT>")` and `.overrideConfigKey("test.app", "<this IT>")`.
- `QuarkusUnitTest` can't share a Surefire/Failsafe run with `@QuarkusTest`: give the `*StartupIT` their own execution.
- Prove it once by breaking the wiring (skip the check): the IT must fail.

## Config checks against the real config
```java
SmallRyeConfig config = new SmallRyeConfigBuilder()
        .withProfile("prod")
        .withSources(new PropertiesConfigSource(properties, "application.properties", 250))
        .withSources(new EnvConfigSource(envVars, 300))
        .build();
checks.refusal(config.getPropertyNames(), key -> config.getOptionalValue(key, String.class), config.getProfiles());
```
Include unrelated variables that merely end like a checked key (`REDIS_TIMEOUT_VALUE`) as cases that must pass.

## Native integration test
```java
@QuarkusIntegrationTest                         // same tests as the @QuarkusTest subclass, against the native binary
class OrderResourceIT extends OrderResourceTest {}
```
`./mvnw verify -Dnative` (or `-Pnative`) builds the image and runs `*IT` against it; with Mandrel in a container: `-Dquarkus.native.container-build=true`.

## Injectable clock
```java
@ApplicationScoped
class ClockProducer { @Produces @DefaultBean Clock clock() { return Clock.systemUTC(); } }

@QuarkusTest
@TestProfile(FixedClockProfile.class)           // or @InjectMock Clock / a mutable test clock bean
class DeadlineJobTest { /* advance the clock, run the job, assert */ }
```
